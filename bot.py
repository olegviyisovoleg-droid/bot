import sqlite3
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes
import asyncio
import logging

# Setup logging
logging.basicConfig(format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', level=logging.INFO)
logger = logging.getLogger(__name__)

# Replace with your bot token and your Telegram user ID
BOT_TOKEN = 8100481152:AAERxObNSP-zleNivgKeFMHyRCHMWVPTOPQ
ADMIN_ID = 6265523902

# Database setup
DB_NAME = 'game_bot.db'

def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users
                 (id INTEGER PRIMARY KEY, username TEXT, balance INTEGER DEFAULT 0)''')
    c.execute('''CREATE TABLE IF NOT EXISTS games
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  player1_id INTEGER, player2_id INTEGER,
                  choice1 TEXT, choice2 TEXT,
                  result1 INTEGER, result2 INTEGER,
                  timestamp DATETIME DEFAULT CURRENT_TIMESTAMP)''')
    conn.commit()
    conn.close()

init_db()

# Pending games dictionary: game_id -> {'player1': id1, 'player2': id2, 'choices': {}, 'group_id': group_id}
pending_games = {}
game_counter = 0

async def start_game(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message.chat.type in ['group', 'supergroup']:
        await update.message.reply_text('Эта команда работает только в группах.')
        return

    args = context.args
    if len(args) != 2:
        await update.message.reply_text('Использование: /startgame @username1 @username2')
        return

    # Get user IDs from mentions
    user1 = None
    user2 = None
    for entity in update.message.parse_entities().items():
        if entity[0] == 'mention':
            try:
                user = await context.bot.get_chat(entity[1][1:])  # remove @
                if not user1:
                    user1 = user
                else:
                    user2 = user
            except:
                pass

    if not user1 or not user2:
        await update.message.reply_text('Не удалось найти указанных пользователей. Убедитесь, что упомянули их правильно.')
        return

    if user1.id == user2.id:
        await update.message.reply_text('Игроки должны быть разными.')
        return

    global game_counter
    game_id = game_counter
    game_counter += 1

    pending_games[game_id] = {
        'player1': user1.id,
        'player2': user2.id,
        'choices': {},
        'group_id': update.message.chat.id
    }

    # Send private messages with choices
    keyboard = [
        [InlineKeyboardButton("Синий", callback_data=f'{game_id}_blue'),
         InlineKeyboardButton("Красный", callback_data=f'{game_id}_red')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    try:
        await context.bot.send_message(user1.id, f'Вы в игре против {user2.username}. Выберите цвет:', reply_markup=reply_markup)
        await context.bot.send_message(user2.id, f'Вы в игре против {user1.username}. Выберите цвет:', reply_markup=reply_markup)
        await update.message.reply_text(f'Игра начата между {user1.username} и {user2.username}. Они получили личные сообщения для выбора.')
    except:
        await update.message.reply_text('Не удалось отправить личные сообщения. Убедитесь, что бот может писать пользователям (они должны начать чат с ботом сначала).')

async def button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    data = query.data.split('_')
    game_id = int(data[0])
    color = data[1]

    if game_id not in pending_games:
        await query.edit_message_text('Игра не найдена или уже завершена.')
        return

    game = pending_games[game_id]
    user_id = query.from_user.id

    if user_id not in [game['player1'], game['player2']]:
        await query.edit_message_text('Вы не участник этой игры.')
        return

    if user_id in game['choices']:
        await query.edit_message_text('Вы уже сделали выбор.')
        return

    game['choices'][user_id] = color
    await query.edit_message_text(f'Вы выбрали {color}. Ждем выбора оппонента.')

    # Check if both chose
    if len(game['choices']) == 2:
        choice1 = game['choices'][game['player1']]
        choice2 = game['choices'][game['player2']]

        if choice1 == 'blue' and choice2 == 'blue':
            result1 = 50
            result2 = 50
        elif choice1 == 'red' and choice2 == 'red':
            result1 = -100
            result2 = -100
        elif choice1 == 'red':
            result1 = 100
            result2 = -200
        else:  # choice1 blue, choice2 red
            result1 = -200
            result2 = 100

        # Update balances in DB
        conn = sqlite3.connect(DB_NAME)
        c = conn.cursor()

        # Ensure users exist
        c.execute('INSERT OR IGNORE INTO users (id, username) VALUES (?, ?)', (game['player1'], (await context.bot.get_chat(game['player1'])).username))
        c.execute('INSERT OR IGNORE INTO users (id, username) VALUES (?, ?)', (game['player2'], (await context.bot.get_chat(game['player2'])).username))

        c.execute('UPDATE users SET balance = balance + ? WHERE id = ?', (result1, game['player1']))
        c.execute('UPDATE users SET balance = balance + ? WHERE id = ?', (result2, game['player2']))

        # Save game
        c.execute('''INSERT INTO games (player1_id, player2_id, choice1, choice2, result1, result2)
                     VALUES (?, ?, ?, ?, ?, ?)''', (game['player1'], game['player2'], choice1, choice2, result1, result2))
        conn.commit()
        conn.close()

        # Send result to group
        player1_name = (await context.bot.get_chat(game['player1'])).username
        player2_name = (await context.bot.get_chat(game['player2'])).username
        msg = f'Игра завершена!\n{player1_name} выбрал {choice1}, {player2_name} выбрал {choice2}.\n{player1_name}: {result1} монет\n{player2_name}: {result2} монет'
        await context.bot.send_message(game['group_id'], msg)

        del pending_games[game_id]

async def team(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message.from_user.id != ADMIN_ID:
        await update.message.reply_text('У вас нет доступа к этой команде.')
        return

    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()

    # Get all games
    c.execute('SELECT * FROM games ORDER BY timestamp DESC')
    games = c.fetchall()

    # Get users balances
    c.execute('SELECT username, balance FROM users ORDER BY balance DESC')
    users = c.fetchall()

    conn.close()

    msg = 'Статистика:\n\nБалансы пользователей:\n'
    for user in users:
        msg += f'{user[0]}: {user[1]} монет\n'

    msg += '\nРезультаты всех игр:\n'
    for game in games:
        player1_name = (await context.bot.get_chat(game[1])).username
        player2_name = (await context.bot.get_chat(game[2])).username
        msg += f'Игра {game[0]} ({game[7]}): {player1_name} ({game[3]}, {game[5]}) vs {player2_name} ({game[4]}, {game[6]})\n'

    await update.message.reply_text(msg)

def main() -> None:
    application = Application.builder().token(BOT_TOKEN).build()

    application.add_handler(CommandHandler('startgame', start_game))
    application.add_handler(CallbackQueryHandler(button))
    application.add_handler(CommandHandler('team', team))

    application.run_polling()

if __name__ == '__main__':
    main()
