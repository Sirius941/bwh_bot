import os
import json
import datetime
import requests
import pytz
import telebot
from dotenv import load_dotenv
from apscheduler.schedulers.background import BackgroundScheduler

# 加载环境变量
load_dotenv()
VEID = os.getenv('VEID')
API_KEY = os.getenv('API_KEY')
TG_TOKEN = os.getenv('TG_TOKEN')
TG_USER_ID = os.getenv('TG_USER_ID')

HISTORY_FILE = 'usage_history.json'
TZ_BJS = pytz.timezone('Asia/Shanghai')

# 初始化 Telegram Bot
bot = telebot.TeleBot(TG_TOKEN)

def load_history():
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}

def save_history(history):
    with open(HISTORY_FILE, 'w', encoding='utf-8') as f:
        json.dump(history, f, indent=4)

def get_vps_status(is_daily_record=False):
    """
    核心逻辑：获取数据并生成消息文本。
    is_daily_record: True 表示凌晨4点的自动任务（会保存记录），False 表示手动检查（只读不存）。
    """
    api_url = f"https://api.64clouds.com/v1/getServiceInfo?veid={VEID}&api_key={API_KEY}"
    try:
        response = requests.get(api_url, timeout=15)
        response.raise_for_status()
        data = response.json()
    except Exception as e:
        return f"⚠️ KiwiVM API 请求失败:\n{e}"

    node_alias = data.get('node_alias', '未知节点')
    multiplier = data.get('monthly_data_multiplier', 1)
    
    total_gb = data['plan_monthly_data'] * multiplier / (1024 ** 3)
    used_gb = data['data_counter'] * multiplier / (1024 ** 3)
    
    reset_timestamp = data['data_next_reset']
    reset_dt = datetime.datetime.fromtimestamp(reset_timestamp, TZ_BJS)
    reset_str = reset_dt.strftime('%Y/%m/%d %H:%M:%S')

    history = load_history()
    today_date_str = datetime.datetime.now(TZ_BJS).strftime('%Y-%m-%d')
    yesterday_date_str = (datetime.datetime.now(TZ_BJS) - datetime.timedelta(days=1)).strftime('%Y-%m-%d')

    # 计算自上次记录以来的流量差值
    usage_diff_str = "无数据（首次启动或缺失）"
    if yesterday_date_str in history:
        yesterday_total_used = history[yesterday_date_str]['used_gb']
        daily_diff = used_gb - yesterday_total_used if used_gb >= yesterday_total_used else used_gb
        usage_diff_str = f"{daily_diff:.2f} GB"

    # 如果是凌晨4点的自动任务，则将当前状态写入 JSON
    if is_daily_record:
        history[today_date_str] = {
            "used_gb": used_gb,
            "total_gb": total_gb,
            "daily_used_gb": daily_diff if 'daily_diff' in locals() else 0,
            "timestamp": datetime.datetime.now(TZ_BJS).strftime('%Y-%m-%d %H:%M:%S')
        }
        save_history(history)
        title_icon = "📅 [每日统计]"
        diff_label = "📉 前一天使用流量"
    else:
        # 手动查询，不修改 history 字典，不执行 save_history()
        title_icon = "🔍 [实时查询]"
        diff_label = "📈 距昨天凌晨4点已用"

    message = (
        f"{title_icon}\n"
        f"🖥 节点编号：{node_alias}\n"
        f"📊 流量：{used_gb:.2f}/{total_gb:.0f} GB\n"
        f"🔄 流量重置日期：{reset_str}\n"
        f"{diff_label}：{usage_diff_str}"
    )
    return message


# ================== Telegram 交互逻辑 ==================

@bot.message_handler(commands=['check'])
def handle_check_command(message):
    """处理 /check 命令"""
    # 安全校验：只响应你自己的 Telegram ID，防止别人搜到你的 Bot 乱按
    if str(message.chat.id) != str(TG_USER_ID):
        bot.reply_to(message, "⛔️ 未经授权的用户。")
        return
    
    bot.reply_to(message, "⏳ 正在获取最新数据，请稍候...")
    
    # 获取实时数据，传入 False 确保不写入 JSON
    result_msg = get_vps_status(is_daily_record=False)
    bot.send_message(TG_USER_ID, result_msg)


def daily_job():
    """凌晨4点的定时任务"""
    print(f"[{datetime.datetime.now(TZ_BJS).strftime('%Y-%m-%d %H:%M:%S')}] 执行凌晨自动统计...")
    # 传入 True，将今日数据持久化到 JSON 中
    result_msg = get_vps_status(is_daily_record=True)
    bot.send_message(TG_USER_ID, result_msg)


if __name__ == '__main__':
    # 设置定时任务（注意这里换成了 BackgroundScheduler）
    scheduler = BackgroundScheduler(timezone=TZ_BJS)
    scheduler.add_job(daily_job, 'cron', hour=4, minute=0)
    scheduler.start()
    
    print("Bot 已启动！")
    print("1. 定时任务已在后台挂载 (每天 04:00)")
    print("2. 正在监听 Telegram 消息 (支持 /check 命令)...")
    
    # 启动 Bot 轮询监听（会阻塞主线程，保持程序一直运行）
    try:
        bot.infinity_polling()
    except (KeyboardInterrupt, SystemExit):
        scheduler.shutdown()
        print("Bot 已停止")