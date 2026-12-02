import os
import logging
import sqlite3
from datetime import datetime, timedelta, timezone

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

# ================= CONFIGURAÇÕES =================

TOKEN = os.getenv("TOKEN")
PIX_KEY = os.getenv("PIX_KEY")
ADMIN_ID = int(os.getenv("ADMIN_ID", "8608203350"))
GROUP_ID = os.getenv("GROUP_ID")

VIDEO_URL = (
    "https://res.cloudinary.com/xfxuollp/video/upload/"
    "video-output-B2EAA184-5827-4E56-BE29-9799BF4160D3-2.mp4"
)
DATABASE = os.getenv("DATABASE_PATH", "bot.db")

if not TOKEN:
    raise ValueError("Configure TOKEN no Railway.")
if not PIX_KEY:
    raise ValueError("Configure PIX_KEY no Railway.")

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

PLANS = {
    "plano_todos": {
        "nome": "Acesso à TODOS Completo",
        "preco": "R$ 8,00",
        "emoji": "🔥",
    },
    "plano_corno": {
        "nome": "Conteúdos De Corno Real",
        "preco": "R$ 7,00",
        "emoji": "🐂",
    },
    "plano_gp": {
        "nome": "GP Bate-Papo + Exibição + Troca",
        "preco": "R$ 5,00",
        "emoji": "💬",
    },
    "plano_gp_promo": {
        "nome": "GP Bate-Papo + Exibição + Troca (Promoção)",
        "preco": "R$ 4,00",
        "emoji": "💬",
    },
}


# ================= BANCO DE DADOS =================

def db():
    return sqlite3.connect(DATABASE)


def init_db():
    with db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                plan_id TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )


def create_order(user_id, username, plan_id):
    with db() as conn:
        cursor = conn.execute(
            """
            INSERT INTO orders
            (user_id, username, plan_id, status, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                user_id,
                username,
                plan_id,
                "waiting_proof",
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        return cursor.lastrowid


def get_order(order_id):
    with db() as conn:
        return conn.execute(
            """
            SELECT id, user_id, username, plan_id, status
            FROM orders WHERE id = ?
            """,
            (order_id,),
        ).fetchone()


def update_status(order_id, status):
    with db() as conn:
        conn.execute(
            "UPDATE orders SET status = ? WHERE id = ?",
            (status, order_id),
        )


# ================= LEMBRETES AUTOMÁTICOS =================

def cancel_reminders(job_queue, user_id):
    job_name = f"reminders_{user_id}"
    for job in job_queue.get_jobs_by_name(job_name):
        job.schedule_removal()


async def reminder_first(context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("reminders_active"):
        return

    await context.bot.send_message(
        chat_id=context.job.chat_id,
        text=(
            "🔥 Está esperando o quê?\n\n"
            "Escolha agora seu plano e venha fazer parte da nossa "
            "comunidade! 💎 Seu acesso está esperando por você. "
            "Não perca essa oportunidade! 🚀"
        ),
    )


async def reminder_promo(context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("reminders_active"):
        return

    keyboard = InlineKeyboardMarkup(
        [[
            InlineKeyboardButton(
                "💬 GARANTIR ACESSO POR R$ 4,00",
                callback_data="plano_gp_promo",
            )
        ]]
    )
    await context.bot.send_message(
        chat_id=context.job.chat_id,
        text=(
            "🎁 Vi que você está indeciso!\n\n"
            "Por isso, vamos te presentear com uma promoção especial! "
            "Entre agora no nosso grupo Bate-Papo por apenas R$ 4,00."
        ),
        reply_markup=keyboard,
    )


async def reminder_repeat(context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("reminders_active"):
        return

    keyboard = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(
                "🔥 Acesso à TODOS Completo (R$8)",
                callback_data="plano_todos",
            )],
            [InlineKeyboardButton(
                "🐂 Conteúdos De Corno Real (R$7)",
                callback_data="plano_corno",
            )],
            [InlineKeyboardButton(
                "💬 Bate-Papo promocional (R$4)",
                callback_data="plano_gp_promo",
            )],
        ]
    )
    await context.bot.send_message(
        chat_id=context.job.chat_id,
        text=(
            "👋 Ainda estamos te esperando!\n"
            "Escolha seu plano para garantir seu acesso. 💎"
        ),
        reply_markup=keyboard,
    )


def schedule_reminders(application, chat_id, user_id):
    job_queue = application.job_queue
    if job_queue is None:
        raise RuntimeError(
            "JobQueue indisponível. Confira se requirements.txt "
            "contém python-telegram-bot[job-queue]>=20,<23."
        )

    cancel_reminders(job_queue, user_id)
    job_name = f"reminders_{user_id}"

    job_queue.run_once(
        reminder_first,
        when=210,  # 3 minutos e 30 segundos
        chat_id=chat_id,
        user_id=user_id,
        name=job_name,
    )
    job_queue.run_once(
        reminder_promo,
        when=390,  # 6 minutos e 30 segundos após /start
        chat_id=chat_id,
        user_id=user_id,
        name=job_name,
    )
    job_queue.run_repeating(
        reminder_repeat,
        interval=600,  # a cada 10 minutos
        first=990,      # primeira repetição: 16 minutos e 30 segundos
        chat_id=chat_id,
        user_id=user_id,
        name=job_name,
    )


# ================= TECLADO E INÍCIO =================

def main_plan_keyboard():
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(
                "🔥 ⬆️ Acesso à TODOS Completo (R$8)",
                callback_data="plano_todos",
            )],
            [InlineKeyboardButton(
                "🐂 🎥 Conteúdos De Corno Real (R$7)",
                callback_data="plano_corno",
            )],
            [InlineKeyboardButton(
                "💬 GP Bate-Papo + Exibição + Troca (R$5)",
                callback_data="plano_gp",
            )],
        ]
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    chat_id = update.effective_chat.id

    cancel_reminders(context.application.job_queue, user_id)
    context.user_data.clear()
    context.user_data["reminders_active"] = True
    schedule_reminders(context.application, chat_id, user_id)

    texto = (
        "🔥 <b>CONTEÚDOS CORNO BR 🇧🇷🐂♠️</b>\n\n"
        "💎 Mais de 5.000 conteúdos exclusivos\n"
        "✅ Atualizações diárias\n"
        "✅ Grupos ativos 24 horas\n"
        "✅ Acesso após confirmação do pagamento\n"
        "⚠️ Promoção por tempo limitado\n\n"
        "👇 <b>ESCOLHA SEU PLANO ABAIXO:</b>"
    )

    try:
        await update.message.reply_video(
            video=VIDEO_URL,
            caption=texto,
            parse_mode="HTML",
            reply_markup=main_plan_keyboard(),
        )
    except Exception:
        logger.exception("Não foi possível enviar o vídeo de apresentação.")
        await update.message.reply_text(
            texto + "\n\nO vídeo não carregou. Escolha seu plano abaixo:",
            parse_mode="HTML",
            reply_markup=main_plan_keyboard(),
        )


# ================= ESCOLHA E PAGAMENTO =================

async def plan_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    plan_id = query.data
    plan = PLANS.get(plan_id)

    if not plan:
        await query.answer("Plano inválido.", show_alert=True)
        return

    user = query.from_user

    # Ao escolher qualquer plano, todos os lembretes são cancelados.
    context.user_data["reminders_active"] = False
    cancel_reminders(context.application.job_queue, user.id)

    order_id = create_order(
        user.id,
        user.username or "",
        plan_id,
    )
    context.user_data["order_id"] = order_id

    texto = (
        f"✅ Plano: <b>{plan['nome']}</b>\n\n"
        f"💰 Valor: <b>{plan['preco']}</b>\n\n"
        "🏦 Pagamento via <b>PIX Nubank</b>\n\n"
        "🔑 <b>Chave PIX (toque e segure para copiar):</b>\n"
        f"<code>{PIX_KEY}</code>\n\n"
        "📸 Envie o comprovante em imagem aqui na conversa.\n\n"
        "Seu pagamento será conferido pelo administrador."
    )

    # A mensagem inicial contém vídeo; nesse caso, editamos a legenda.
    if query.message and query.message.video:
        await query.edit_message_caption(
            caption=texto,
            parse_mode="HTML",
        )
    else:
        await query.edit_message_text(
            text=texto,
            parse_mode="HTML",
        )


# ================= RECEBIMENTO DO COMPROVANTE =================

async def receive_proof(update: Update, context: ContextTypes.DEFAULT_TYPE):
    order_id = context.user_data.get("order_id")

    if not order_id:
        await update.message.reply_text(
            "Escolha um plano primeiro digitando /start."
        )
        return

    order = get_order(order_id)

    if not order or order[4] != "waiting_proof":
        await update.message.reply_text(
            "Este pedido não está aguardando comprovante. "
            "Digite /start para fazer um novo pedido."
        )
        return

    _, user_id, username, plan_id, status = order
    plan = PLANS[plan_id]
    update_status(order_id, "awaiting_review")

    keyboard = InlineKeyboardMarkup(
        [[
            InlineKeyboardButton(
                "✅ APROVAR",
                callback_data=f"approve:{order_id}",
            ),
            InlineKeyboardButton(
                "❌ RECUSAR",
                callback_data=f"reject:{order_id}",
            ),
        ]]
    )

    caption = (
        "🧾 <b>NOVO COMPROVANTE DE PAGAMENTO</b>\n\n"
        f"📦 Pedido: #{order_id}\n"
        f"👤 Cliente: {update.effective_user.full_name}\n"
        f"🆔 ID: <code>{user_id}</code>\n"
        f"📱 Usuário: @{username or 'não informado'}\n\n"
        f"📋 Plano: {plan['nome']}\n"
        f"💰 Valor esperado: {plan['preco']}\n\n"
        "⚠️ Confira o recebimento diretamente no banco "
        "antes de aprovar."
    )

    try:
        await context.bot.send_photo(
            chat_id=ADMIN_ID,
            photo=update.message.photo[-1].file_id,
            caption=caption,
            parse_mode="HTML",
            reply_markup=keyboard,
        )
        await update.message.reply_text(
            "📸 Comprovante recebido!\n\n"
            "⏳ Seu pagamento está em análise. "
            "Você receberá uma mensagem após a conferência."
        )
    except Exception:
        update_status(order_id, "waiting_proof")
        logger.exception("Erro ao encaminhar comprovante.")
        await update.message.reply_text(
            "Não foi possível encaminhar seu comprovante. "
            "Tente novamente mais tarde."
        )


# ================= DECISÃO DO ADMINISTRADOR =================

async def admin_decision(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query

    if query.from_user.id != ADMIN_ID:
        await query.answer(
            "Você não tem autorização.",
            show_alert=True,
        )
        return

    await query.answer()

    action, order_id_text = query.data.split(":")
    order_id = int(order_id_text)
    order = get_order(order_id)

    if not order or order[4] != "awaiting_review":
        await query.answer(
            "Este pedido já foi processado ou não está disponível.",
            show_alert=True,
        )
        return

    _, user_id, username, plan_id, status = order
    plan = PLANS[plan_id]

    if action == "reject":
        update_status(order_id, "rejected")
        await context.bot.send_message(
            chat_id=user_id,
            text=(
                "❌ Seu comprovante não foi aprovado.\n\n"
                "Entre em contato com o administrador para "
                "verificar o pagamento."
            ),
        )
        await query.edit_message_caption(
            caption=(
                "❌ <b>PAGAMENTO RECUSADO</b>\n\n"
                f"Pedido: #{order_id}\n"
                f"Cliente ID: {user_id}\n"
                f"Plano: {plan['nome']}"
            ),
            parse_mode="HTML",
        )
        return

    if action == "approve":
        if not GROUP_ID:
            await query.answer(
                "GROUP_ID ainda não foi configurado no Railway.",
                show_alert=True,
            )
            return

        with db() as conn:
            result = conn.execute(
                """
                UPDATE orders SET status = 'processing'
                WHERE id = ? AND status = 'awaiting_review'
                """,
                (order_id,),
            )
            if result.rowcount != 1:
                await query.answer("Pedido já processado.", show_alert=True)
                return

        try:
            invite = await context.bot.create_chat_invite_link(
                chat_id=int(GROUP_ID),
                name=f"Pedido {order_id}",
                member_limit=1,
                expire_date=datetime.now(timezone.utc) + timedelta(hours=24),
            )
            await context.bot.send_message(
                chat_id=user_id,
                text=(
                    "✅ <b>Pagamento confirmado!</b>\n\n"
                    f"🎉 Plano: {plan['nome']}\n"
                    f"💰 Valor: {plan['preco']}\n\n"
                    "🔗 Seu convite individual:\n"
                    f"{invite.invite_link}\n\n"
                    "⚠️ Este convite permite uma única entrada "
                    "e expira em 24 horas."
                ),
                parse_mode="HTML",
            )
            update_status(order_id, "approved")
            await query.edit_message_caption(
                caption=(
                    "✅ <b>PAGAMENTO APROVADO</b>\n\n"
                    f"Pedido: #{order_id}\n"
                    f"Cliente ID: {user_id}\n"
                    f"Plano: {plan['nome']}\n\n"
                    "Convite individual enviado."
                ),
                parse_mode="HTML",
            )
        except Exception:
            update_status(order_id, "awaiting_review")
            logger.exception("Erro na aprovação do pedido.")
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=(
                    f"⚠️ Erro ao finalizar o pedido #{order_id}. "
                    "Confira as permissões do bot e tente novamente."
                ),
            )


# ================= COMANDO PARA VER O ID DO GRUPO =================

async def group_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    await update.message.reply_text(
        f"🆔 ID deste grupo:\n<code>{update.effective_chat.id}</code>",
        parse_mode="HTML",
    )


# ================= INICIALIZAÇÃO =================

def main():
    init_db()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))

    app.add_handler(
        CallbackQueryHandler(
            plan_selected,
            pattern=r"^plano_",
        )
    )
    app.add_handler(
        CallbackQueryHandler(
            admin_decision,
            pattern=r"^(approve|reject):[0-9]+$",
        )
    )

    app.add_handler(CommandHandler("grupo", group_id))

    app.add_handler(
        MessageHandler(
            filters.PHOTO & filters.ChatType.PRIVATE,
            receive_proof,
        )
    )

    print("Bot iniciado com sucesso!")
    app.run_polling()


if __name__ == "__main__":
    main()
