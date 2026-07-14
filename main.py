import os
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ApplicationBuilder, ContextTypes, CommandHandler, CallbackQueryHandler
from autogen_ext.models.openai import OpenAIChatCompletionClient
from autogen_core.models import UserMessage, ModelInfo
from telegram.constants import ChatAction
import asyncio

load_dotenv()
BOT_TOKEN = os.getenv("TG_API")
LLM_API_KEY = os.getenv("GEMINI_API_KEY")
LLM_MODEL = os.getenv("LLM_MODEL")

llm_client = OpenAIChatCompletionClient(
    model=LLM_MODEL,
    api_key=LLM_API_KEY,
    model_info=ModelInfo(structured_output=True, vision=False, 
                         function_calling=True, json_output=True, family="gemini")
)

chat_contexts = {}

class QuizMasterAgent:
    """
    Агент, который генерирует вопросы викторины и проверяет ответы.
    """
    def __init__(self, llm_client):
        self.client = llm_client
        self.used_questions = set()

    async def generate_question(self, message=None):
        """
        Генерирует новый вопрос викторины.

        Принимает необязательный параметр message 
        для отправки промежуточного уведомления в Telegram.
        Проверяет, чтобы вопрос не повторялся.
        """
        if message:
            await message.reply_text("🤔 Мяв, генерируется вопрос...")
        prompt = [
            UserMessage(
                content="Think of a short quiz question with 4 answer options A), B), C), D) "
                "and indicate the correct answer separated by |, " \
                "for example: Question? A) ... B) ... C) ... D) ... | B. " \
                "Don't repeat questions. Write in Russian.",
                source="system"
            )
        ]
        response = await self.client.create(prompt)
        question_text = response.content if hasattr(response, 'content') else "Ошибка генерации вопроса"
        print(f"[QuizMaster] Сгенерирован вопрос: {question_text}")
        while question_text in self.used_questions:
            response = await self.client.create(prompt)
            question_text = response.content if hasattr(response, 'content') else "Ошибка генерации вопроса"
        self.used_questions.add(question_text)
        return question_text

    async def check_answer(self, user_answer, correct_answer, message=None):
        """
        Генерирует новый вопрос викторины.

        Принимает необязательный параметр message 
        для отправки промежуточного уведомления в Telegram.
        Проверяет, чтобы вопрос не повторялся.
        """
        if message:
            await message.reply_text("⌛ Проверяем правильность ответа, мрр...")
        is_correct = user_answer.strip().lower() == correct_answer.strip().lower()
        print(f"[QuizMaster] Ответ пользователя: {user_answer} | Верно: {is_correct}")
        return is_correct

class StoryAgent:
    """
    Агент, который создаёт забавные истории или факты на основе вопроса и ответа пользователя.
    """
    def __init__(self, llm_client):
        self.client = llm_client

    async def generate_story(self, question, user_answer, correct, message=None):
        """
        Генерирует короткую забавную историю или факт.

        Параметры:
        - question: текст вопроса
        - user_answer: ответ пользователя
        - correct: результат проверки (True/False)
        - message: необязательный объект сообщения для отправки уведомления в Telegram
        """
        if message:
            await message.reply_text("✍ Мяу, создаём забавную историю...")
        prompt_text = f"Make a short funny story or fact about the question: '{question}', user replied: '{user_answer}', correctness: {correct}, add meow at the end of the message and write in Russian."
        prompt = [UserMessage(content=prompt_text, source="system")]
        response = await self.client.create(prompt)
        story_text = response.content if hasattr(response, 'content') else ""
        print(f"[StoryAgent] Сгенерирована история/факт: {story_text}")
        return story_text

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Обработчик команды /start.

    Создаёт контекст для пользователя и предлагает начать викторину.
    """
    chat_id = update.message.chat_id
    chat_contexts[chat_id] = {
        "quiz_agent": QuizMasterAgent(llm_client),
        "story_agent": StoryAgent(llm_client),
        "current_question": None,
        "correct_answer": None
    }
    keyboard = [[InlineKeyboardButton("Начать викторину", callback_data="start_quiz")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text("👋 Привет! Готов сыграть в викторину, мурр?", 
                                    reply_markup=reply_markup)

async def start_quiz(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Callback-обработчик кнопки "Начать викторину".

    Извлекает контекст пользователя и запускает генерацию нового вопроса.
    """
    query = update.callback_query
    chat_id = query.message.chat_id
    agents = chat_contexts.get(chat_id)
    await query.answer()
    await send_question(chat_id, context, agents, query.message)

async def send_question(chat_id, context, agents, message):
    """
    Отправляет пользователю вопрос викторины с вариантами ответов.

    Параметры:
    - chat_id: идентификатор чата
    - context: контекст Telegram
    - agents: словарь с агентами и текущим вопросом
    - message: объект сообщения для отправки уведомлений о процессе
    """

    await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
    await asyncio.sleep(1)

    question_text = await agents["quiz_agent"].generate_question(message)
    agents["current_question"] = question_text

    if "|" in question_text:
        question_text, correct_answer = question_text.split("|")
        agents["correct_answer"] = correct_answer.strip()
    else:
        agents["correct_answer"] = "A"

    options = []
    for line in question_text.splitlines():
        if line.strip().startswith(("A)", "B)", "C)", "D)")):
            letter = line[0]
            options.append(InlineKeyboardButton(line.strip(), callback_data=f"answer_{letter}"))

    keyboard = [options[i:i+2] for i in range(0, len(options), 2)]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await context.bot.send_message(chat_id=chat_id,
                                   text=f"**Вопрос:**\n{question_text}",
                                   parse_mode="Markdown", reply_markup=reply_markup)

async def handle_answer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Обрабатывает выбор ответа пользователем.

    Проверяет правильность ответа, генерирует забавную историю и отправляет результат пользователю.
    Предлагает перейти к следующему вопросу.
    """
    query = update.callback_query
    chat_id = query.message.chat_id
    user_answer = query.data.replace("answer_", "")
    agents = chat_contexts.get(chat_id)
    if not agents or not agents.get("current_question"):
        await query.answer("Сначала напиши /start")
        return

    correct_answer = agents["correct_answer"]

    await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
    await asyncio.sleep(1)

    is_correct = await agents["quiz_agent"].check_answer(user_answer, correct_answer, query.message)
    story = await agents["story_agent"].generate_story(agents["current_question"],
                                                       user_answer, is_correct, query.message)

    reply = f"{'✅ Верно, мяу!' if is_correct else '❌ Фрр, неверно!'}\n{story}"
    await query.message.reply_text(reply)

    agents["current_question"] = None
    agents["correct_answer"] = None

    keyboard = [[InlineKeyboardButton("Следующий вопрос", callback_data="start_quiz")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await query.message.reply_text("Готов к следующему вопросу, мяв?", reply_markup=reply_markup)

if __name__ == "__main__":
    if not BOT_TOKEN or not LLM_API_KEY:
        print("Ошибка: проверьте переменные окружения")
    else:
        app = ApplicationBuilder().token(BOT_TOKEN).connect_timeout(30).read_timeout(30).write_timeout(30).build()
        app.add_handler(CommandHandler("start", start))
        app.add_handler(CallbackQueryHandler(start_quiz, pattern="start_quiz"))
        app.add_handler(CallbackQueryHandler(handle_answer, pattern="answer_"))
        print("Bot is running...")
        app.run_polling()
