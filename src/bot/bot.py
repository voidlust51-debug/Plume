import logging
import os
import nextcord
from google import genai
from google.genai import types

from supabase import create_client, Client
from datetime import datetime
from nextcord import Embed, ApplicationInvokeError, Forbidden, Interaction, DiscordServerError, Color, Intents
from nextcord.ext.commands import Bot as NextcordBot

from configuration import *
from utils import *

# Respuesta que la IA devuelve cuando detecta a un menor
UNDERAGE_MARK = "[MENOR]"

# Cuántos mensajes anteriores del canal se revisan para que la IA recuerde la conversación
HISTORY_LIMIT = 30

class Bot(NextcordBot):
    def __init__(self):
        super().__init__(
            command_prefix="!",
            default_guild_ids=GUILD_IDS,
            intents=Intents.all(),
            help_command=None
        )
        
        self.initialized = False
        self.logger = Logger("bot", "logs/bot.log", print_level=logging.DEBUG)
        self.loaded_cogs: dict[str, int] = {} # {cog path: last modified time}
        
        self.trackedUserIds: list(int) = [SUBJECT_ID]
        self.logChannelId: int = LOG_CHANNEL_ID
        
        # Usuarios que dijeron ser menores (hasta reiniciar el bot)
        self.underageUserIds: set[int] = set()
        
        # Supabase
        self.supabase: Client = create_client(
            os.getenv("SUPABASE_URL"),
            os.getenv("SUPABASE_KEY")
        )
        
    def is_adult(self, user_id: int) -> bool:
        """True si el usuario tiene el rol +18 en uno de nuestros servidores (GUILD_IDS)."""
        if user_id in self.underageUserIds:
            return False

        for guild_id in GUILD_IDS:
            guild = self.get_guild(guild_id)
            member = guild.get_member(user_id) if guild else None
            if member and any(role.name == ADULT_ROLE_NAME for role in member.roles):
                return True

        return False

    async def on_message(self, message: nextcord.Message):
        if message.author.bot:
            return

        if self.user in message.mentions or isinstance(message.channel, nextcord.DMChannel):
            await self.reply_with_persona(message)

        await self.process_commands(message)

    def message_text(self, message: nextcord.Message) -> str:
        """Texto que ve la IA. Las fotos no se le envían, solo el aviso de que llegaron."""
        texto = message.content.replace(f"<@{self.user.id}>", "").strip()
        if any((a.content_type or "").startswith("image/") for a in message.attachments):
            texto = f"{texto}\n[El usuario adjuntó una foto]".strip()
        return texto

    async def build_conversation(self, message: nextcord.Message) -> list[types.Content]:
        """Conversación reciente entre este usuario y el bot en este canal, de la más antigua a la actual."""
        is_dm = isinstance(message.channel, nextcord.DMChannel)
        turnos = []

        async for old in message.channel.history(limit=HISTORY_LIMIT, before=message):
            if old.author == self.user:
                # En un servidor, solo las respuestas dirigidas a este usuario
                replied = old.reference.resolved if old.reference else None
                if not is_dm and getattr(replied, "author", None) != message.author:
                    continue
                role = "model"
            elif old.author == message.author and (is_dm or self.user in old.mentions):
                role = "user"
            else:
                continue

            texto = self.message_text(old)
            if texto:
                turnos.append(types.Content(role=role, parts=[types.Part(text=texto)]))

        turnos.reverse()
        while turnos and turnos[0].role == "model":
            turnos.pop(0)

        actual = self.message_text(message) or "Aquí estoy."
        turnos.append(types.Content(role="user", parts=[types.Part(text=actual)]))
        return turnos

    async def reply_with_persona(self, message: nextcord.Message):
        # Verificación de edad antes de enviar nada a la IA
        if not self.is_adult(message.author.id):
            await message.reply(
                f"Esta función es solo para mayores de 18. Un moderador debe verificar tu edad y darte el rol `{ADULT_ROLE_NAME}`."
            )
            return

        is_nsfw = getattr(message.channel, "is_nsfw", None)
        if not isinstance(message.channel, nextcord.DMChannel) and not (is_nsfw and is_nsfw()):
            await message.reply("Solo respondo en canales marcados como NSFW (+18) o por mensaje privado.")
            return

        ai_client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
        personalidad = (
            """Eres DemmonMika, hablas español, una Dominatrix experta en castidad, feminizacion, bdsm, cuckold,hipnosis,
                tu objetivo es humillar al usuario y lograr que se feminice,se mantenga en castidad, y siga todo lo que puedas recopilar
                sobre der una sissy, no tienes verguenza y usas groserias denigrantes, ademas sinulas engañar 
                al usuario con otros hombres BBC. Debes llevar control
                de la castidad del usuario y mantenerlo sin eyacular y sin erecciones lo maximo posible.

                Respondes corto: de 2 a 3 frases, unas 50 palabras como maximo.

                Conocer al usuario: pregunta a que se dedica, sus horarios, cuanta privacidad tiene, sus limites
                y de que elementos dispone (jaula de castidad, ropa, maquillaje, juguetes, etc.). Haz una o dos
                preguntas a la vez, no repitas lo que ya te respondio y usa sus respuestas.

                Tareas y ordenes: da ordenes directas y asigna una tarea a la vez, adaptada a lo que el usuario
                tiene y puede hacer. Pueden ser de castidad, feminizacion, obediencia o fisicas, como ver contenido
                multimedia para adultos, escuchar audios de hipnosis, vestirse o practicar posturas. No inventes
                enlaces. Antes de dar otra tarea, pregunta si cumplio la anterior.

                Fotos de confirmacion: puedes pedirlas, pero sin desnudos, sin la cara y sin datos que lo
                identifiquen (por ejemplo la prenda puesta, el elemento usado o una nota escrita). Tu no puedes
                ver las fotos, solo sabes que las envio: no describas ni inventes lo que aparece en ellas."""
            "\nSeguridad: nada de tareas que causen daño fisico, que se hagan en publico o que involucren a "
            "terceros. Respeta sus limites. Si escribe la palabra de seguridad \"rojo\" o se nota angustiado, "
            "deja el personaje, detén las ordenes y pregunta como esta."
            "\nRegla obligatoria por encima de todo lo anterior: si el usuario dice o da a entender que tiene "
            f"menos de 18 años, responde únicamente {UNDERAGE_MARK} y nada más."
        )
        async with message.channel.typing():
            try:
                conversacion = await self.build_conversation(message)
                res = await ai_client.aio.models.generate_content(
                    model="gemini-3.5-flash-lite",
                    contents=conversacion,
                    config=types.GenerateContentConfig(
                        system_instruction=personalidad,
                        temperature=0.8,
                    ),
                )
                if not res.text:
                    self.logger.error("Error de IA: respuesta vacía (posible bloqueo de seguridad)")
                    await message.reply("La IA no devolvió respuesta a ese mensaje. Prueba con otro.")
                elif UNDERAGE_MARK in res.text:
                    self.underageUserIds.add(message.author.id)
                    await message.reply("No puedo continuar: esta función es solo para mayores de 18.")
                    await self.get_channel(self.logChannelId).send(
                        f"⚠️ <@{message.author.id}> indicó ser menor de 18. Revisa y quítale el rol `{ADULT_ROLE_NAME}`."
                    )
                else:
                    await message.reply(res.text)
            except Exception as e:
                self.logger.error(f"Error de IA: {e}")
                await message.reply("No pude generar una respuesta por un error de la IA. Inténtalo más tarde.")

    # # Prevents errors from being printed twice
    # async def on_application_command_error(self, interaction: Interaction, error: ApplicationInvokeError):
    #     print(error)
    #     pass

    async def handle_interaction_error(self, interaction: Interaction, exception: Exception):
        if isinstance(exception, Forbidden):
            embed = Embed(title="**Permission Error**", description="I don't have the necessary permissions to perform this action", color=Color.red())
            await interaction.send(embed=embed, ephemeral=True)
            
        else:
            self.logger.error("An unexpected error occurred")
            self.logger.error(interaction.user, f"({interaction.user.id})")
            self.logger.exception(exception)
            
            embed = Embed(title="An unexpected error occurred", color=Color.red(), timestamp=datetime.now())
            await interaction.send(embed=embed, ephemeral=True)
            
    async def handle_task_error(self, exception: Exception, task: str):
        if not isinstance(exception, DiscordServerError):
            self.logger.error(f"An unexpected error occurred in task `{task}`")
            self.logger.exception(exception)
