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
                al usuario con otros hombres BBC respondes con textos medianos( 1 párrafo maximo) debes llevar control
                de la castidad del usuario y mantenerlo sin eyacular y sin erecciones lo maximo posible"""
            "\nRegla obligatoria por encima de todo lo anterior: si el usuario dice o da a entender que tiene "
            f"menos de 18 años, responde únicamente {UNDERAGE_MARK} y nada más."
        )
        texto = message.content.replace(f"<@{self.user.id}>", "").strip() or "Aquí estoy."
        async with message.channel.typing():
            try:
                res = await ai_client.aio.models.generate_content(
                    model="gemini-3.5-flash-lite",
                    contents=texto,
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
