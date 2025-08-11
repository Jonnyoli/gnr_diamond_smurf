import discord
from discord.ext import commands
from discord import ui, app_commands
from datetime import datetime, timedelta
import json
import os
import threading
from fastapi import FastAPI
import uvicorn
import re

BOT_TOKEN = "MTQwNDE4NTg5MTc2ODg5MzUzMg.GXIzB0.C-jxQkdLeeICDSgq9kfR4J7Tou4xmlrzRiYldI"  # troca pelo teu token real
APP_ID = 1404185891768893532  # teu application id
GUILD_ID = 1147878941630136360  # teu guild id

LOG_FILE = "log_acoes.json"

intents = discord.Intents.default()
intents.members = True


# --- Funções para carregar e salvar logs ---
def carregar_logs():
    if not os.path.exists(LOG_FILE):
        return []
    with open(LOG_FILE, "r", encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            return []

def salvar_logs(logs):
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(logs, f, indent=4, default=str)

# Verifica se usuário está em CP ativa
def participante_em_cp_ativa(user_id: int) -> bool:
    logs = carregar_logs()
    for log in logs:
        if log.get("finalizado"):
            continue
        for p in log.get("participantes", []):
            if p["id"] == user_id and p["saida"] is None:
                return True
    return False

# Verifica se user está em serviço (simulado pelo log de pontos)
def usuario_esta_em_servico(user_id: str) -> bool:
    logs = carregar_logs()
    logs_usuario = [log for log in logs if log.get("user_id") == user_id]
    for log in reversed(logs_usuario):
        if log["acao"] in ["Saiu de Serviço", "Fechou Serviço"]:
            return False
        if log["acao"] == "Entrou em Serviço":
            return True
    return False

# Finaliza CPs abertas do usuário
def finalizar_cps_ativas_do_usuario(user_id: int):
    logs = carregar_logs()
    mudou = False
    agora = datetime.utcnow()
    for log in logs:
        if log.get("autor_id") == str(user_id) and not log.get("finalizado", False):
            log["finalizado"] = True
            log["hora_finalizacao"] = agora.isoformat()
            mudou = True
    if mudou:
        salvar_logs(logs)


# --- View e Modals ---

class CPView(ui.View):
    def __init__(self, numero: int, autor: discord.Member):
        super().__init__(timeout=None)
        self.numero = numero
        self.autor = autor
        self.inicio = datetime.utcnow()
        self.participantes = []  # lista de (member, entrada:datetime, saida:datetime|None)
        self.comandantes = []    # mesma estrutura
        self.message = None

    # Botão adicionar participante
    @ui.button(label="Adicionar Participante", style=discord.ButtonStyle.green)
    async def botao_adicionar_participante(self, interaction: discord.Interaction, button: ui.Button):
        if interaction.user.id != self.autor.id:
            await interaction.response.send_message("Só o autor pode usar isto.", ephemeral=True)
            return
        modal = AddMemberModal(self, "participante")
        await interaction.response.send_modal(modal)

    # Botão remover participante
    @ui.button(label="Remover Participante", style=discord.ButtonStyle.red)
    async def botao_remover_participante(self, interaction: discord.Interaction, button: ui.Button):
        if interaction.user.id != self.autor.id:
            await interaction.response.send_message("Só o autor pode usar isto.", ephemeral=True)
            return
        modal = RemoveMemberModal(self)
        await interaction.response.send_modal(modal)

    # Botão finalizar CP
    @ui.button(label="Finalizar CP", style=discord.ButtonStyle.gray)
    async def botao_finalizar_cp(self, interaction: discord.Interaction, button: ui.Button):
        if interaction.user.id != self.autor.id:
            await interaction.response.send_message("Só o autor pode usar isto.", ephemeral=True)
            return

        agora = datetime.utcnow()

        logs = carregar_logs()
        for log in logs:
            if log.get("numero") == self.numero and log.get("autor_id") == str(self.autor.id) and not log.get("finalizado", False):
                # Marca a CP como finalizada
                log["finalizado"] = True
                log["hora_finalizacao"] = agora.isoformat()

                # Atualiza todos participantes ativos para saída = agora e status removido
                for p in log.get("participantes", []):
                    if p["saida"] is None:
                        p["saida"] = agora.isoformat()

                for c in log.get("comandantes", []):
                    if c["saida"] is None:
                        c["saida"] = agora.isoformat()
                break
        salvar_logs(logs)

        # Atualiza a lista local para refletir as saídas
        def marcar_saida(lista):
            for i, (m, ent, sai) in enumerate(lista):
                if sai is None:
                    lista[i] = (m, ent, agora)

        marcar_saida(self.participantes)
        marcar_saida(self.comandantes)

        # Desabilita botões após finalizar
        for child in self.children:
            child.disabled = True

        await self.atualizar_embed(finalizado=True)
        await self.message.edit(view=self)
        await interaction.response.send_message(f"✅ CP #{self.numero} finalizada.", ephemeral=True)

    async def atualizar_embed(self, finalizado=False):
        embed = discord.Embed(
            title=f"📋 Registo de CP #{self.numero}",
            color=discord.Color.green() if finalizado else discord.Color.blue()
        )

        def format_membro(membro):
            m, ent, sai = membro
            ent_str = ent.strftime("%H:%M:%S")
            if sai:
                sai_str = sai.strftime("%H:%M:%S")
                status = "Removido"
                return f"{m.mention} (Entrada: {ent_str} + Saída: {sai_str}, Status: {status})"
            else:
                status = "Ativo"
                return f"{m.mention} (Entrada: {ent_str}, Status: {status})"

        # Se finalizado, mostra participantes com entrada/saída e depois tempo total
        if not finalizado:
            # Mostra participantes
            participantes_str = "\n".join(format_membro(p) for p in self.participantes) or "Nenhum"
            embed.add_field(name="👥 Participantes", value=participantes_str, inline=False)

            # Comandantes
            comandantes_str = "\n".join(format_membro(c) for c in self.comandantes) or "Nenhum"
            embed.add_field(name="👮 Comandantes", value=comandantes_str, inline=False)

            # Informação
            embed.add_field(name="ℹ️ Informações",
                            value=f"Início: {self.inicio.strftime('%H:%M:%S')}\nEstado: ❗ Em andamento",
                            inline=False)

        else:
            # finalizado: mostra participantes (com entrada/saída) tbm
            participantes_str = "\n".join(format_membro(p) for p in self.participantes) or "Nenhum"
            embed.add_field(name="👥 Participantes", value=participantes_str, inline=False)

            comandantes_str = "\n".join(format_membro(c) for c in self.comandantes) or "Nenhum"
            embed.add_field(name="👮 Comandantes", value=comandantes_str, inline=False)

            # Busca dados do log para fim e tempo total
            logs = carregar_logs()
            inicio = self.inicio
            fim = None
            for log in logs:
                if log.get("numero") == self.numero and log.get("autor_id") == str(self.autor.id) and log.get("finalizado", False):
                    inicio = datetime.fromisoformat(log["inicio"])
                    fim = datetime.fromisoformat(log["hora_finalizacao"])
                    break

            tempo_patrulha = fim - inicio if fim else timedelta()
            tempo_str = str(tempo_patrulha).split(".")[0]  # retira microssegundos

            info_valor = (
                f"Início: {inicio.strftime('%H:%M:%S')}\n"
                f"Fim: {fim.strftime('%H:%M:%S') if fim else '??:??:??'}\n"
                f"Tempo de patrulha: {tempo_str}\n"
                f"Estado: ✅ Finalizado"
            )
            embed.add_field(name="ℹ️ Informações", value=info_valor, inline=False)

        embed.set_footer(text=f"Iniciado por: {self.autor.display_name}")
        embed.timestamp = discord.utils.utcnow()

        if self.message:
            await self.message.edit(embed=embed, view=self)


class AddMemberModal(ui.Modal):
    def __init__(self, view: CPView, tipo: str):
        super().__init__(title=f"Adicionar {tipo.capitalize()}")
        self.view_ref = view
        self.tipo = tipo
        self.user_input = ui.TextInput(label="ID do utilizador para adicionar", placeholder="Ex: 123456789012345678", required=True)
        self.add_item(self.user_input)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            user_id = int(self.user_input.value.strip())
        except ValueError:
            await interaction.response.send_message("ID inválido.", ephemeral=True)
            return

        user = interaction.guild.get_member(user_id)
        if not user:
            await interaction.response.send_message("Utilizador não encontrado no servidor.", ephemeral=True)
            return

        lista = self.view_ref.participantes if self.tipo == "participante" else self.view_ref.comandantes

        # Verifica se já está ativo
        for m, ent, sai in lista:
            if m.id == user.id and sai is None:
                await interaction.response.send_message(f"Utilizador já está como {self.tipo} ativo.", ephemeral=True)
                return

        agora = datetime.utcnow()
        lista.append((user, agora, None))

        # Atualiza o embed SEM mudar para finalizado
        await self.view_ref.atualizar_embed(finalizado=False)

        # Atualiza o log json
        logs = carregar_logs()
        for log in logs:
            if log.get("numero") == self.view_ref.numero and log.get("autor_id") == str(self.view_ref.autor.id) and not log.get("finalizado", False):
                nova_entrada = {
                    "id": user.id,
                    "nome": user.display_name,
                    "entrada": agora.isoformat(),
                    "saida": None
                }
                if self.tipo == "participante":
                    log["participantes"].append(nova_entrada)
                else:
                    log["comandantes"].append(nova_entrada)
                break
        salvar_logs(logs)

        await interaction.response.send_message(f"✅ `{user.display_name}` adicionado como {self.tipo}.", ephemeral=True)


class RemoveMemberModal(ui.Modal):
    def __init__(self, view: CPView):
        super().__init__(title="Remover membro")
        self.view_ref = view
        self.user_input = ui.TextInput(label="ID do utilizador para remover", placeholder="Ex: 123456789012345678", required=True)
        self.add_item(self.user_input)

    async def on_submit(self, interaction: discord.Interaction):
        try:
            user_id = int(self.user_input.value.strip())
        except ValueError:
            await interaction.response.send_message("ID inválido.", ephemeral=True)
            return

        agora = datetime.utcnow()

        def marcar_saida(lista):
            for i, (m, ent, sai) in enumerate(lista):
                if m.id == user_id:
                    if sai is not None:
                        return False
                    lista[i] = (m, ent, agora)
                    return True
            return None

        res_p = marcar_saida(self.view_ref.participantes)
        res_c = marcar_saida(self.view_ref.comandantes)

        if res_p is False or res_c is False:
            await interaction.response.send_message("Este membro já foi removido.", ephemeral=True)
            return
        if res_p is None and res_c is None:
            await interaction.response.send_message("Utilizador não encontrado.", ephemeral=True)
            return

        # Atualiza embed sem finalizar
        await self.view_ref.atualizar_embed(finalizado=False)

        # Atualiza log JSON
        logs = carregar_logs()
        for log in logs:
            if log.get("numero") == self.view_ref.numero and log.get("autor_id") == str(self.view_ref.autor.id) and not log.get("finalizado", False):
                for p in log["participantes"]:
                    if p["id"] == user_id and p["saida"] is None:
                        p["saida"] = agora.isoformat()
                for c in log["comandantes"]:
                    if c["id"] == user_id and c["saida"] is None:
                        c["saida"] = agora.isoformat()
                break
        salvar_logs(logs)

        await interaction.response.send_message("✅ Utilizador removido com sucesso.", ephemeral=True)


# --- Bot e comando ---

class CPBot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix="/", intents=intents, application_id=APP_ID)

    async def setup_hook(self):
        guild = discord.Object(id=GUILD_ID)
        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)
        print("Comandos sincronizados")

    async def on_ready(self):
        print(f"Bot {self.user} online!")


bot = CPBot()


@bot.tree.command(name="cp", description="Iniciar registo de uma CP")
@app_commands.describe(
    numero="Número da CP",
    participantes="Mencione os participantes (ex: @user1 @user2)",
    comandante="Comandante principal (opcional)"
)
async def cp(interaction: discord.Interaction, numero: int, participantes: str, comandante: discord.Member = None):
    await interaction.response.defer()



    # Extrai IDs dos mentions
    ids = re.findall(r"<@!?(\d+)>", participantes)
    membros = []
    for uid in ids:
        mem = interaction.guild.get_member(int(uid))
        if not mem:
            await interaction.followup.send(f"Utilizador com ID {uid} não encontrado no servidor.", ephemeral=True)
            return
        membros.append(mem)

    if not membros:
        await interaction.followup.send("Por favor, mencione pelo menos um participante válido.", ephemeral=True)
        return

    # Verifica se todos estão em serviço - aqui só valida se estão em CP ativa (simples)
    for m in membros:
        if participante_em_cp_ativa(m.id):
            await interaction.followup.send(f"❌ O participante {m.mention} já está em CP ativa e não pode entrar novamente.", ephemeral=True)
            return

    # Fecha CPs anteriores do autor
    finalizar_cps_ativas_do_usuario(interaction.user.id)

    agora = datetime.utcnow()

    view = CPView(numero, interaction.user)

    # Adiciona participantes ao view
    for m in membros:
        view.participantes.append((m, agora, None))

    # Adiciona comandante
    if comandante:
        if participante_em_cp_ativa(comandante.id):
            await interaction.followup.send(f"❌ O comandante {comandante.mention} já está em CP ativa e não pode entrar novamente.", ephemeral=True)
            return
        view.comandantes.append((comandante, agora, None))

    # Salva no log
    logs = carregar_logs()
    log_entrada = {
        "numero": numero,
        "autor_id": str(interaction.user.id),
        "inicio": agora.isoformat(),
        "finalizado": False,
        "participantes": [{"id": m.id, "nome": m.display_name, "entrada": agora.isoformat(), "saida": None} for m, _, _ in view.participantes],
        "comandantes": [{"id": c.id, "nome": c.display_name, "entrada": agora.isoformat(), "saida": None} for c, _, _ in view.comandantes]
    }
    logs.append(log_entrada)
    salvar_logs(logs)

    await interaction.followup.send(f"✅ CP #{numero} iniciada com {len(membros)} participantes.", ephemeral=False)

    embed = discord.Embed(
        title=f"📋 Registo de CP #{numero}",
        description="CP iniciada. Use os botões para adicionar/remover participantes ou finalizar.",
        color=discord.Color.blue(),
        timestamp=discord.utils.utcnow()
    )
    embed.add_field(name="👥 Participantes", value="\n".join(m.mention for m, _, _ in view.participantes))
    if comandante:
        embed.add_field(name="👮 Comandante", value=comandante.mention)
    else:
        embed.add_field(name="👮 Comandante", value="Nenhum")

    msg = await interaction.channel.send(embed=embed, view=view)
    view.message = msg


# --- API ---

app = FastAPI()

@app.get("/")
async def raiz():
    return {"status": "OK", "mensagem": "Bot a correr"}

def run_api():
    uvicorn.run(app, host="0.0.0.0", port=8080)

# --- Executar API numa thread paralela ---
threading.Thread(target=run_api, daemon=True).start()

bot.run(BOT_TOKEN)
