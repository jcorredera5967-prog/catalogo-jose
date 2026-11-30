import os, time, asyncio, logging, threading, csv, io, urllib.request
from html import escape
from http.server import HTTPServer, BaseHTTPRequestHandler
from telegram import Update, InlineQueryResultArticle, InputTextMessageContent, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, InlineQueryHandler, MessageHandler, filters, ContextTypes

TOKEN = os.environ.get("BOT_TOKEN", "")
TOKEN_AVISOS = os.environ.get("TELEGRAM_BOT_TOKEN", "")
URL_CSV = "https://jcorredera5967-prog.github.io/catalogo-jose/catalogo.csv"
URL_WEB = "https://jcorredera5967-prog.github.io/catalogo-jose/index_v2.html"

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpcore").setLevel(logging.CRITICAL)
logging.getLogger("httpx").setLevel(logging.CRITICAL)
logging.getLogger("telegram").setLevel(logging.CRITICAL)
cache_filas = []
ultima_carga = 0

class PingHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot Catalogo activo")

def iniciar_puerto_web():
    port = int(os.environ.get("PORT", 10000))
    HTTPServer(("0.0.0.0", port), PingHandler).serve_forever()

def obtener_catalogo():
    global cache_filas, ultima_carga
    if not cache_filas or (time.time() - ultima_carga > 300):
        try:
            req = urllib.request.urlopen(URL_CSV + "?v=" + str(int(time.time())), timeout=15)
            texto = req.read().decode("utf-8-sig")
            cache_filas = list(csv.DictReader(io.StringIO(texto)))[::-1]
            ultima_carga = time.time()
        except Exception as e:
            logging.error("Error cargando CSV: %s", e)
    return cache_filas

async def buscar_inline(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.inline_query.query.strip().lower()
    if len(query) < 2:
        return
    filas = await asyncio.to_thread(obtener_catalogo)
    resultados = []
    for idx, row in enumerate(filas):
        titulo = row.get("Título", "")
        director = row.get("Director", "")
        reparto = row.get("Reparto", "")
        if query in titulo.lower() or query in director.lower() or query in reparto.lower():
            cat = row.get("Categoría", "")
            carpeta = row.get("Carpeta", "")
            sinopsis = row.get("Sinopsis", "")
            if len(sinopsis) > 220:
                sinopsis = sinopsis[:220] + "..."
            enlace = row.get("Enlace", "")
            foto = row.get("Imagen", "")
            texto_msg = f"🎬 <b>{escape(titulo)}</b>\n📁 {escape(cat)} · {escape(carpeta)}\n\n{escape(sinopsis)}"
            botones = []
            if enlace.startswith("tg:") or enlace.startswith("http"):
                botones.append([InlineKeyboardButton("▶ Ver en Telegram", url=enlace)])
            botones.append([InlineKeyboardButton("🌐 Abrir Catálogo Completo", url=URL_WEB)])
            resultados.append(
                InlineQueryResultArticle(
                    id=str(idx),
                    title=titulo,
                    description=f"{cat} | {carpeta}",
                    thumbnail_url=foto if foto.startswith("http") else None,
                    input_message_content=InputTextMessageContent(texto_msg, parse_mode="HTML"),
                    reply_markup=InlineKeyboardMarkup(botones)
                )
            )
            if len(resultados) >= 15:
                break
    await update.inline_query.answer(resultados, cache_time=60)

async def bienvenida(update: Update, context: ContextTypes.DEFAULT_TYPE):
    for miembro in update.message.new_chat_members:
        if miembro.is_bot:
            continue
        nombre = escape(miembro.first_name)
        texto = (
            f"👋 ¡Bienvenido/a, <b>{nombre}</b>!\n\n"
            "🎬 Aquí tienes acceso directo a todo nuestro catálogo de películas y series.\n"
            f"💡 <i>Truco: Escribe @{context.bot.username} seguido de un título en el chat para buscar al instante.</i>"
        )
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("🎬 Abrir Catálogo Web", url=URL_WEB)]])
        msg = await update.message.reply_text(texto, parse_mode="HTML", reply_markup=kb)
        context.application.create_task(borrar_bienvenida(msg))


async def borrar_bienvenida(msg):
    await asyncio.sleep(120)
    try:
        await msg.delete()
    except Exception:
        pass

# Los identificadores se configuran como variables privadas del alojamiento.
PARES = {}
for a, b in (("CHAT_VIDEOTECA", "CHAT_SAGAS"), ("CHAT_SERIES_CLASICAS", "CHAT_SERIETECA")):
    x, y = os.getenv(a), os.getenv(b)
    if x and y:
        PARES[int(x)] = int(y)
        PARES[int(y)] = int(x)

async def avisar_novedad(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message or update.channel_post
    if not msg or msg.chat_id not in PARES or (msg.from_user and msg.from_user.is_bot):
        return
    texto = msg.caption or msg.text or ""
    video = bool(msg.video or (msg.document and (msg.document.mime_type or "").startswith("video/")))
    if not video and "#novedad" not in texto.casefold():
        return
    if msg.media_group_id:
        clave = (msg.chat_id, msg.media_group_id)
        vistos = context.bot_data.setdefault("albumes", {})
        if clave in vistos:
            return
    titulo = texto.replace("#novedad", "").strip()[:700] or (msg.document.file_name if msg.document else None) or "Nuevo vídeo"
    enlace = msg.link
    botones = [[InlineKeyboardButton("Abrir catálogo", url=URL_WEB)]]
    if enlace:
        botones.insert(0, [InlineKeyboardButton("Ver publicación original", url=enlace)])
    await context.bot.send_message(chat_id=PARES[msg.chat_id], text=f"🎬 NUEVA PUBLICACIÓN\n\n{titulo}\n\nOrigen: {msg.chat.title or 'Telegram'}", reply_markup=InlineKeyboardMarkup(botones))
    if msg.media_group_id:
        vistos[clave] = True
        if len(vistos) > 2000:
            vistos.pop(next(iter(vistos)))

async def error_seguro(update, context):
    logging.error("Error de Telegram: %s", type(context.error).__name__)

async def ejecutar():
    if not TOKEN or not TOKEN_AVISOS or TOKEN == TOKEN_AVISOS:
        raise RuntimeError("Configura dos tokens diferentes en Render")
    if len(PARES) != 4:
        raise RuntimeError("Configura los cuatro grupos en Render")
    catalogo = Application.builder().token(TOKEN).build()
    avisos = Application.builder().token(TOKEN_AVISOS).build()
    catalogo.add_handler(InlineQueryHandler(buscar_inline))
    catalogo.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, bienvenida))
    avisos.add_handler(MessageHandler(filters.ALL, avisar_novedad))
    for app in (catalogo, avisos):
        app.add_error_handler(error_seguro)
    async with catalogo, avisos:
        try:
            for app in (catalogo, avisos):
                await app.start()
                await app.updater.start_polling(allowed_updates=["message", "channel_post", "inline_query"], drop_pending_updates=False)
            logging.info("Los dos bots están activos")
            await asyncio.Event().wait()
        finally:
            for app in (avisos, catalogo):
                if app.updater.running:
                    await app.updater.stop()
                if app.running:
                    await app.stop()

def main():
    threading.Thread(target=iniciar_puerto_web, daemon=True).start()
    try:
        asyncio.run(ejecutar())
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        logging.error("No se pudieron iniciar los bots: %s", type(exc).__name__)
        raise SystemExit(1) from None

if __name__ == "__main__":
    main()
