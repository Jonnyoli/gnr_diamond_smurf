import discord
from discord.ext import commands
from discord import app_commands
import datetime
import json
import os
from dotenv import load_dotenv
import requests

GUILD_ID = 1147878941630136360  # Troca para o teu ID real
APP_ID = 1404184837748953219  # teu application id



TOKEN = "MTQwNDE4NDgzNzc0ODk1MzIxOQ.GIo4qk.iemMu-nZArIHcJ6SpDZbnCsfdBvwqXAGZ9F0w0"

if TOKEN is None:
    print("❌ Não foi possível carregar o TOKEN.")
else:
    print("✅ TOKEN carregado com sucesso")

intents = discord.Intents.all()
intents.guilds = True
intents.members = True
intents.message_content = True


bot = commands.Bot(command_prefix="/", intents=intents)

FICHEIRO_REGISTOS = "registos_bot.json"
LOG_FILE = "log_acoes.json"

def registar_log_acao(user_id, nome, acao, detalhes=""):
    log_entry = {
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "user_id": user_id,
        "nome": nome,
        "acao": acao,
        "detalhes": detalhes
    }
    if os.path.exists(LOG_FILE):
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            try:
                historico = json.load(f)
            except json.JSONDecodeError:
                historico = []
    else:
        historico = []

    historico.append(log_entry)

    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(historico, f, indent=4, ensure_ascii=False)

if os.path.exists(FICHEIRO_REGISTOS):
    with open(FICHEIRO_REGISTOS, "r", encoding="utf-8") as f:
        try:
            registos = json.load(f)
            if not isinstance(registos, dict):
                registos = {}
        except json.JSONDecodeError:
            registos = {}
else:
    registos = {}

class PontoView(discord.ui.View):
    def __init__(self, user_id, user_avatar_url):
        super().__init__(timeout=None)
        self.user_id = user_id
        self.user_avatar_url = user_avatar_url
        self.pausa_ativa = False

    async def criar_embed(self, interaction, status="Serviço em aberto", pausa_msg=None):
        uid = str(self.user_id)
        dados = registos.get(uid, {"nome": "Desconhecido", "dias": [], "pausas": []})
        nome = dados.get("nome", "Desconhecido")
        dias = dados.get("dias", [])

        if not dias:
            entrada_fmt = "N/A"
            saida_fmt = "N/A"
            duracao_str = "0:00:00"
            total_horas = 0
            data_ini = "N/A"
            data_fim = "N/A"
            hora_fim = "N/A"
        else:
            dia_atual = dias[-1]
            entrada = dia_atual.get("entrada")
            saida = dia_atual.get("saida")
            entrada_dt = datetime.datetime.strptime(entrada, "%Y-%m-%d %H:%M:%S") if entrada else None
            saida_dt = datetime.datetime.strptime(saida, "%Y-%m-%d %H:%M:%S") if saida else None

            entrada_fmt = entrada_dt.strftime("%A, %d de %B de %Y %H:%M") if entrada_dt else "N/A"
            saida_fmt = saida_dt.strftime("%A, %d de %B de %Y %H:%M") if saida_dt else "Em aberto"

            duracao = None
            if entrada_dt and saida_dt:
                duracao = saida_dt - entrada_dt
            elif entrada_dt:
                duracao = datetime.datetime.now() - entrada_dt

            duracao_str = str(duracao).split(".")[0] if duracao else "N/A"
            total_horas = round(duracao.total_seconds() / 3600, 2) if duracao else 0

            data_ini = entrada_dt.strftime("%d/%m/%Y") if entrada_dt else "N/A"
            data_fim = saida_dt.strftime("%d/%m/%Y") if saida_dt else datetime.datetime.now().strftime("%d/%m/%Y")
            hora_fim = saida_dt.strftime("%H:%M") if saida_dt else datetime.datetime.now().strftime("%H:%M")

        embed = discord.Embed(
            title=status,
            color=discord.Color.green() if "Iniciado" in status else
                  discord.Color.orange() if "Pausa" in status else
                  discord.Color.red() if "Finalizado" in status else
                  discord.Color.blue()
        )

        embed.set_author(name=nome)
        embed.set_thumbnail(url=self.user_avatar_url)

        embed.add_field(name="👤 Utilizador", value=f"@{nome}", inline=False)
        embed.add_field(name="▶️ Início", value=entrada_fmt, inline=True)
        embed.add_field(name="⏹️ Término", value=saida_fmt, inline=True)
        embed.add_field(name="⏱️ Tempo total", value=duracao_str, inline=False)

        resumo_texto = (
            f"• Duração: {duracao_str}\n"
            f"• Horas totais: {total_horas}h\n"
            f"• Data: {data_ini} a {data_fim}\n"
            f"Versão 1.0 - Smurf • {data_fim} {hora_fim}"
        )
        if pausa_msg:
            resumo_texto += f"\n\n⚠️ {pausa_msg}"

        embed.add_field(name="📊 Resumo", value=resumo_texto, inline=False)
        embed.set_footer(text=f"ID: {uid}")

        return embed

    @discord.ui.button(label="🚪 Entrar em Serviço", style=discord.ButtonStyle.success, row=0)
    async def entrar_servico(self, interaction: discord.Interaction, button: discord.ui.Button):
        user_id = str(interaction.user.id)
        nome = interaction.user.name
        agora = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if user_id not in registos:
            registos[user_id] = {"nome": nome, "dias": [], "pausas": []}

        dias = registos[user_id]["dias"]
        if dias and "entrada" in dias[-1] and "saida" not in dias[-1]:
            await interaction.response.send_message(f"❌ **{nome}**, você já está em serviço!", ephemeral=True)
            return

        dias.append({"entrada": agora})
        with open(FICHEIRO_REGISTOS, "w") as f:
            json.dump(registos, f, indent=4)

        registar_log_acao(user_id, nome, "Entrou em Serviço")

        self.pausa_ativa = False
        for child in self.children:
            if hasattr(child, "custom_id") and child.custom_id == "pausar_button":
                child.label = "☕ Iniciar Pausa"
                child.style = discord.ButtonStyle.primary
                break

        embed = await self.criar_embed(interaction, status="▶️ Serviço Iniciado")
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="☕ Iniciar Pausa", style=discord.ButtonStyle.primary, row=0, custom_id="pausar_button")
    async def pausar(self, interaction: discord.Interaction, button: discord.ui.Button):
        user_id = str(self.user_id)
        nome = interaction.user.name
        agora = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if user_id not in registos or not registos[user_id]["dias"]:
            await interaction.response.send_message(f"❌ **{nome}**, você não está em serviço para pausar!", ephemeral=True)
            return

        dias = registos[user_id]["dias"]
        if "saida" in dias[-1]:
            await interaction.response.send_message(f"❌ **{nome}**, o serviço já foi fechado.", ephemeral=True)
            return

        pausas = registos[user_id]["pausas"]

        if not self.pausa_ativa:
            pausas.append({"inicio": agora})
            with open(FICHEIRO_REGISTOS, "w") as f:
                json.dump(registos, f, indent=4)

            self.pausa_ativa = True
            button.label = "⏯️ Retomar Trabalho"
            button.style = discord.ButtonStyle.secondary

            registar_log_acao(user_id, nome, "Iniciou Pausa")

            embed = await self.criar_embed(interaction, status="☕ Pausa Iniciada", pausa_msg=f"Pausa iniciada às {agora}.")
            await interaction.response.edit_message(embed=embed, view=self)

        else:
            if not pausas or "fim" in pausas[-1]:
                await interaction.response.send_message(f"❌ **{nome}**, você não iniciou uma pausa!", ephemeral=True)
                return

            pausas[-1]["fim"] = agora
            with open(FICHEIRO_REGISTOS, "w") as f:
                json.dump(registos, f, indent=4)

            inicio = datetime.datetime.strptime(pausas[-1]["inicio"], "%Y-%m-%d %H:%M:%S")
            fim = datetime.datetime.strptime(agora, "%Y-%m-%d %H:%M:%S")
            duracao_pausa = fim - inicio

            self.pausa_ativa = False
            button.label = "☕ Iniciar Pausa"
            button.style = discord.ButtonStyle.primary

            registar_log_acao(user_id, nome, "Terminou Pausa", f"Duração: {duracao_pausa}")

            embed = await self.criar_embed(interaction, status="✅ Pausa Finalizada", pausa_msg=f"Pausa finalizada às {agora}. Duração: {duracao_pausa}.")
            await interaction.response.edit_message(embed=embed, view=self)


    @discord.ui.button(label="⏹️ Fechar Serviço", style=discord.ButtonStyle.danger, row=0)
    async def fechar_servico(self, interaction: discord.Interaction, button: discord.ui.Button):
        nome_clicou = interaction.user.name
        agora = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        user_id = str(interaction.user.id)  # Uso user da interação

        if user_id not in registos or not registos[user_id]["dias"]:
            await interaction.response.send_message(
                f"❌ **{nome_clicou}**, o serviço não está aberto para fechar.",
                ephemeral=True
            )
            return

        dias = registos[user_id]["dias"]
        if "saida" in dias[-1]:
            await interaction.response.send_message(
                f"❌ **{nome_clicou}**, o serviço já foi fechado.",
                ephemeral=True
            )
            return

        dias[-1]["saida"] = agora

        inicio_dt = datetime.datetime.strptime(dias[-1]["entrada"], "%Y-%m-%d %H:%M:%S")
        fim_dt = datetime.datetime.strptime(agora, "%Y-%m-%d %H:%M:%S")
        duracao_servico = fim_dt - inicio_dt

        with open(FICHEIRO_REGISTOS, "w") as f:
            json.dump(registos, f, indent=4)

        registar_log_acao(user_id, nome_clicou, "Fechou Serviço", f"Duração: {duracao_servico}")

        try:
            finalizar_cps_ativas_do_usuario(interaction.user.id)
        except NameError:
            pass  # Caso não exista, ignora

        button.disabled = True

        mensagem_extra = None
        if interaction.user.id != int(self.user_id):
            mensagem_extra = f"⚠️ Serviço fechado por outro utilizador: {interaction.user.display_name}"

        embed = await self.criar_embed(interaction, status="⏹️ Serviço Finalizado", pausa_msg=mensagem_extra)

        await interaction.response.edit_message(embed=embed, view=None)


        api_url = "http://localhost:5000/registrar_servico"
        payload = {
            "usuario": registos[user_id]["nome"],
            "entrada": dias[-1]["entrada"],
            "saida": agora,
            "duracao_servico": str(duracao_servico)
        }
        headers = {"Content-Type": "application/json"}

        try:
            response = requests.post(api_url, json=payload, headers=headers)
            if interaction.user.guild_permissions.administrator:
                if response.status_code == 200:
                    await interaction.followup.send(f"✅ **{nome_clicou}**, dados enviados com sucesso!", ephemeral=True)
                else:
                    await interaction.followup.send(f"❌ **{nome_clicou}**, erro ao enviar dados: {response.status_code}", ephemeral=True)
        except Exception as e:
            if interaction.user.guild_permissions.administrator:
                await interaction.followup.send(f"❌ **{nome_clicou}**, erro ao enviar para o site: {str(e)}", ephemeral=True)

@bot.tree.command(name="ponto", description="Abre a interface de ponto com os botões.")
@app_commands.guilds(discord.Object(id=GUILD_ID))
async def ponto_command(interaction: discord.Interaction):
    try:
        descricao = (
            "🟢 **Bot de Gestão de Ponto**\n\n"
            "Use os botões abaixo para:\n"
            "🚪 **Entrar em Serviço** - Começar o seu turno.\n"
            "☕ **Iniciar Pausa** - Fazer uma pausa durante o serviço.\n"
            "⏹️ **Fechar Serviço** - Terminar o seu turno e enviar o registo.\n\n"
            "Clique no botão 'Entrar em Serviço' para começar."
        )

        embed_inicial = discord.Embed(
            title="🕒 Gestão de Ponto - Instruções",
            description=descricao,
            color=discord.Color.blurple()
        )

        embed_inicial.set_footer(text="GNR © 2025 Smurf Edicion")

        avatar_url = str(interaction.user.display_avatar.url)

        view = PontoView(user_id=interaction.user.id, user_avatar_url=avatar_url)

        await interaction.response.send_message(embed=embed_inicial, view=view)

    except Exception as e:
        await interaction.response.send_message(f"❌ Erro ao abrir a interface de ponto: {str(e)}", ephemeral=True)


@bot.event
async def on_ready():
    await bot.tree.sync(guild=discord.Object(id=GUILD_ID))
    print(f"Bot está online como {bot.user}!")


async def get_members():
    guild = bot.get_guild(GUILD_ID)
    if not guild:
        return []
        
    role_id = 1147878941974077478  # substitui pelo ID da role que queres filtrar
    role = guild.get_role(role_id)
    if not role:
        return []

    membros = []
    async for member in guild.fetch_members(limit=None):
        if role in member.roles:
            membros.append(f"@{member.name}")
    return membros

# Define os IDs dos cargos que queres mostrar
CARGO_IDS = {
    1147878942099906675: "Comandante-Geral",
    1295137039645282314: "Tentente-General",
    1147878942099906675: "Comandante-Geral",
    1147878942099906674: "Major-General",
    1371979085768691792: "Brigadeiro-General",
    1328275784879570964: "Coronel",
    1147878942066364495: "Tenente Coronel",
    1147878942066364493: "Major",
    1223666812068040778: "Capitão",
    1147878942066364490: "Tenente",
    1328323809648054313: "Alferes",
    1273223192340598885: "Aspirante Oficial",
    1263884839237718088: "Sargento Mor",
    1263884687340732466: "Sargento Chefe",
    1147878942024400984: "Primeiro Sargento",
    1147878942024400982: "Segundo Sargento",
    1366111180246093956: "Furriel",
    1366110811692728350: "Cabo Mor",
    1282815824092205066: "Cabo Chefe",
    1192168841162264586: "Cabo",
    1147891354253406273: "Guarda Principal",
    1147878942024400980: "Guarda",
    1220872536938643547: "Guarda Provisorio"
}

async def get_members():
    guild = bot.get_guild(GUILD_ID)
    membros_por_cargo = {nome: [] for nome in CARGO_IDS.values()}

    # Busca todos os membros
    async for member in guild.fetch_members(limit=None):
        # Verifica se o membro tem algum dos cargos
        for role_id, nome_cargo in CARGO_IDS.items():
            role = guild.get_role(role_id)
            if role in member.roles:
                membros_por_cargo[nome_cargo].append(member.display_name)  # <- AQUI
                break  # evita contar o mesmo membro em vários cargos

    # Ordena alfabeticamente cada lista de membros
    for cargo in membros_por_cargo:
        membros_por_cargo[cargo].sort()

    return membros_por_cargo




def run_bot():
    try:
        bot.run(TOKEN)
    except Exception as e:
        print(f"Erro ao iniciar o bot: {e}")


if __name__ == "__main__":
    run_bot()