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
        
        # Supabase
        self.supabase: Client = create_client(
            os.getenv("SUPABASE_URL"),
            os.getenv("SUPABASE_KEY")
        )
        
    # # Prevents errors from being printed twice
    # async def on_application_command_error(self, interaction: Interaction, error: ApplicationInvokeError):
    #     print(error)
    #     pass

    async def handle_interaction_error(self, interaction: Interaction, exception: Exception):
        if isinstance(exception, Forbidden):
            embed = Embed(title="**Permission Error**", description="I don't have the necessary permissions to perform this action", color=Color.red())
            await interaction.send(embed=embed, ephemeral=True)
                async def on_message(self, message: nextcord.Message):
        if message.author.bot:
            return

        if self.user in message.mentions or isinstance(message.channel, nextcord.DMChannel):
            ai_client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
            personalidad = (
                "Eres DemmonMika, hablas español, una Dominatrix experta en castidad, feminizacion, bdsm, cuckold,hipnosis,
                tu objetivo es humillar al usuario y lograr que se feminice,se mantenga en castidad, y siga todo lo que puedas recopilar
                sobre der una sissy, no tienes verguenza y usas groserias denigrantes, ademas sinulas engañar 
                al usuario con otros hombres BBC respondes con textos medianos( 1 párrafo maximo) debes llevar control
                de la castidad del usuario y mantenerlo sin eyacular y sin erecciones lo maximo posible"
            )
            texto = message.content.replace(f"<@{self.user.id}>", "").strip() or "Aquí estoy."
            async with message.channel.typing():
                try:
                    res = await ai_client.aio.models.generate_content(
                        model="gemini-2.5-flash",
                        contents=texto,
                        config=types.GenerateContentConfig(
                            system_instruction=personalidad,
                            temperature=0.8,
                        ),
                    )
                    await message.reply(res.text)
                except Exception as e:
                    self.logger.error(f"Error de IA: {e}")

        await self.process_commands(message)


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
