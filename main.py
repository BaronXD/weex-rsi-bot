import requests
import hmac
import hashlib
import base64
import time
import json
import os
import numpy as np
from threading import Thread
from flask import Flask

# Environment variables (set these in Replit Secrets)
API_KEY = os.environ.get('weex_26e465ba74dfbc9fefe18acd0f4f17f1')
API_SECRET = os.environ.get('33d8322a0064efd11bc4bed2afb660d4d019dfa430879fda04d308f258e7b058')
PASSPHRASE = os.environ.get('BotPass12345678')
BASE_URL = 'https://api-contract.weex.com'  # Futures API base
SYMBOL = 'cmt_btcusdt'  # Example: BTC/USDT perpetual
INTERVAL = '1m'  # 1-minute candles
RSI_PERIOD = 14
QUANTITY = 0.001  # Adjust based on min size (e.g., 0.001 BTC contracts ~100 USDT at 10x leverage)

def generate_signature(method, path, query_string='', body=''):
    timestamp = str(int(time.time() * 1000))
    message = timestamp + method.upper() + path
    if query_string:
        message += '?' + query_string
    if body:
        message += body
    hmac_key = hmac.new(API_SECRET.encode(), message.encode(), hashlib.sha256)
    signature = base64.b64encode(hmac_key.digest()).decode()
    return timestamp, signature

def api_request(method, endpoint, params=None, body=None):
    path = '/capi/v2' + endpoint
    query_string = ''
    if params:
        query_string = '&'.join([f"{k}={v}" for k, v in sorted(params.items())])
    body_str = json.dumps(body) if body else ''
    timestamp, signature = generate_signature(method, path, query_string, body_str)
    url = BASE_URL + path
    if query_string:
        url += '?' + query_string
    headers = {
        'ACCESS-KEY': API_KEY,
        'ACCESS-SIGN': signature,
        'ACCESS-TIMESTAMP': timestamp,
        'ACCESS-PASSPHRASE': PASSPHRASE,
        'Content-Type': 'application/json'
    }
    if method == 'GET':
        response = requests.get(url, headers=headers)
    elif method == 'POST':
        response = requests.post(url, headers=headers, data=body_str)
    return response.json()

def get_klines():
    params = {
        'symbol': SYMBOL,
        'interval': INTERVAL,
        'limit': RSI_PERIOD + 1  # One extra for diff
    }
    return api_request('GET', '/market/kline', params)

def calculate_rsi(klines):
    closes = np.array([float(k[4]) for k in klines['data']])  # [time, open, high, low, close, vol]
    deltas = np.diff(closes)
    gains = np.where(deltas > 0, deltas, 0)
    losses = np.where(deltas < 0, -deltas, 0)
    avg_gain = np.mean(gains[:RSI_PERIOD])
    avg_loss = np.mean(losses[:RSI_PERIOD])
    if avg_loss == 0:
        return 100
    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    for i in range(RSI_PERIOD, len(gains)):
        curr_gain = gains[i]
        curr_loss = losses[i]
        avg_gain = (avg_gain * (RSI_PERIOD - 1) + curr_gain) / RSI_PERIOD
        avg_loss = (avg_loss * (RSI_PERIOD - 1) + curr_loss) / RSI_PERIOD
        if avg_loss == 0:
            rs = float('inf')
        else:
            rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
    return rsi

def get_position():
    params = {'symbol': SYMBOL}
    resp = api_request('GET', '/account/position', params)
    positions = resp.get('data', [])
    for pos in positions:
        if pos['symbol'] == SYMBOL and float(pos['positionAmt']) != 0:
            return pos['side'], float(pos['positionAmt'])  # 'LONG' or 'SHORT', quantity
    return None, 0

def place_order(side, quantity, reduce_only=False):
    body = {
        'symbol': SYMBOL,
        'side': side.upper(),  # 'BUY' or 'SELL'
        'type': 'MARKET',
        'quantity': quantity,
        'reduceOnly': reduce_only
    }
    return api_request('POST', '/trade/order', body=body)

# Flask for keep-alive
app = Flask(__name__)
@app.route('/')
def home():
    return "Bot is alive!"

def run_flask():
    app.run(host='0.0.0.0', port=8080, debug=False, use_reloader=False)

Thread(target=run_flask).start()

# Main bot loop
while True:
    try:
        klines = get_klines()
        rsi = calculate_rsi(klines)
        print(f"Current RSI: {rsi}")
        
        side, qty = get_position()
        
        if side is None:
            if rsi < 30:
                place_order('buy', QUANTITY, reduce_only=False)  # Open long
                print("Opened LONG")
            elif rsi > 70:
                place_order('sell', QUANTITY, reduce_only=False)  # Open short
                print("Opened SHORT")
        elif side == 'LONG':
            if rsi > 60:
                place_order('sell', qty, reduce_only=True)  # Close long
                print("Closed LONG")
        elif side == 'SHORT':
            if rsi < 40:
                place_order('buy', qty, reduce_only=True)  # Close short
                print("Closed SHORT")
        
    except Exception as e:
        print(f"Error: {e}")
    
    time.sleep(60)  # Check every minute