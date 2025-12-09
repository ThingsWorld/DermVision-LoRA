import os
import json
import base64
import time
import uuid
from flask import Flask, render_template, request, jsonify
from flask_cors import CORS
import requests

app = Flask(__name__)
CORS(app)

# 配置
UPLOAD_FOLDER = 'uploads'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'bmp', 'gif'}
API_URL = "http://localhost:22025/v1/chat/completions"
ALLOWED_TEMP_DIR = "/home/qz/work/bishi/llm/tmp"

# 会话存储（实际应用中应该使用数据库）
sessions = {}

# 确保目录存在
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(ALLOWED_TEMP_DIR, exist_ok=True)

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def save_temp_image(base64_data):
    """保存临时图片并返回文件路径"""
    unique_filename = f"temp_{uuid.uuid4().hex}.jpg"
    temp_file_path = os.path.join(ALLOWED_TEMP_DIR, unique_filename)
    
    with open(temp_file_path, 'wb') as tmp_file:
        img_data = base64.b64decode(base64_data)
        tmp_file.write(img_data)
    
    return temp_file_path

def cleanup_temp_file(file_path):
    """清理临时文件"""
    if file_path and os.path.exists(file_path):
        try:
            os.unlink(file_path)
            print(f"已清理临时文件: {file_path}")
        except Exception as e:
            print(f"清理临时文件失败: {e}")

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        return jsonify({'error': '没有选择文件'}), 400
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': '没有选择文件'}), 400
    
    if file and allowed_file(file.filename):
        try:
            filename = os.path.join(UPLOAD_FOLDER, file.filename)
            file.save(filename)
            
            with open(filename, "rb") as img_file:
                img_base64 = base64.b64encode(img_file.read()).decode('utf-8')
            
            img_data_url = f"data:image/jpeg;base64,{img_base64}"
            
            # 创建新的会话
            session_id = str(uuid.uuid4())
            sessions[session_id] = {
                'image_url': img_data_url,
                'image_base64': img_base64,
                'messages': [],
                'created_at': time.time()
            }
            
            return jsonify({
                'success': True,
                'filename': file.filename,
                'image_url': img_data_url,
                'session_id': session_id,
                'message': '文件上传成功'
            })
        except Exception as e:
            return jsonify({'error': f'处理文件时出错: {str(e)}'}), 500
    
    return jsonify({'error': '不支持的文件类型'}), 400

@app.route('/analyze', methods=['POST'])
def analyze_image():
    temp_file_path = None
    
    try:
        data = request.json
        if not data or 'image_url' not in data:
            return jsonify({'error': '缺少图片数据'}), 400
        
        if data['image_url'].startswith('data:image'):
            base64_data = data['image_url'].split(',')[1]
            temp_file_path = save_temp_image(base64_data)
            file_url = f"file://{temp_file_path}"
            print(f"创建临时文件: {temp_file_path}")
        else:
            file_url = data['image_url']
        
        payload = {
            "model": "Qwen2-VL-7B-Finetuned",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "请分析这张皮肤镜图像，描述观察到的皮肤镜特征。"},
                        {"type": "image_url", "image_url": {"url": file_url}}
                    ]
                }
            ]
        }
        
        print(f"发送请求到API...")
        response = requests.post(
            API_URL,
            headers={"Content-Type": "application/json"},
            json=payload,
            timeout=60
        )
        
        time.sleep(0.5)
        
        if response.status_code == 200:
            result = response.json()
            if 'choices' in result and len(result['choices']) > 0:
                analysis_result = result['choices'][0]['message']['content']
                
                cleanup_temp_file(temp_file_path)
                
                return jsonify({
                    'success': True,
                    'analysis': analysis_result,
                    'raw_response': result
                })
            else:
                return jsonify({'error': 'API返回格式异常'}), 500
        else:
            return jsonify({
                'error': f'API请求失败: {response.status_code}',
                'details': response.text
            }), response.status_code
            
    except Exception as e:
        cleanup_temp_file(temp_file_path)
        return jsonify({'error': f'分析过程中出错: {str(e)}'}), 500

@app.route('/chat', methods=['POST'])
def chat():
    """聊天接口"""
    try:
        data = request.json
        if not data or 'session_id' not in data or 'message' not in data:
            return jsonify({'error': '缺少必要参数'}), 400
        
        session_id = data['session_id']
        user_message = data['message']
        
        # 获取会话
        if session_id not in sessions:
            return jsonify({'error': '会话不存在或已过期'}), 404
        
        session = sessions[session_id]
        
        # 保存用户消息
        session['messages'].append({
            'role': 'user',
            'content': user_message,
            'timestamp': time.time()
        })
        
        # 构建消息历史
        messages = []
        
        # 添加系统提示（如果有）
        if 'system_prompt' in data:
            messages.append({
                "role": "system",
                "content": data['system_prompt']
            })
        
        # 添加图片和初始分析
        if len(session['messages']) == 1:  # 第一次对话
            messages.append({
                "role": "user",
                "content": [
                    {"type": "text", "text": "请分析这张皮肤镜图像，描述观察到的皮肤镜特征。"},
                    {"type": "image_url", "image_url": {"url": f"file://{save_temp_image(session['image_base64'])}"}}
                ]
            })
        
        # 添加历史消息
        for msg in session['messages']:
            messages.append({
                "role": msg['role'],
                "content": msg['content'] if isinstance(msg['content'], list) else msg['content']
            })
        
        # 构建请求
        payload = {
            "model": "Qwen2-VL-7B-Finetuned",
            "messages": messages,
            "max_tokens": 1000
        }
        
        # 发送请求
        response = requests.post(
            API_URL,
            headers={"Content-Type": "application/json"},
            json=payload,
            timeout=60
        )
        
        if response.status_code == 200:
            result = response.json()
            if 'choices' in result and len(result['choices']) > 0:
                ai_response = result['choices'][0]['message']['content']
                
                # 保存AI回复
                session['messages'].append({
                    'role': 'assistant',
                    'content': ai_response,
                    'timestamp': time.time()
                })
                
                return jsonify({
                    'success': True,
                    'response': ai_response,
                    'session_id': session_id,
                    'raw_response': result
                })
            else:
                return jsonify({'error': 'API返回格式异常'}), 500
        else:
            return jsonify({
                'error': f'API请求失败: {response.status_code}',
                'details': response.text
            }), response.status_code
            
    except Exception as e:
        return jsonify({'error': f'聊天过程中出错: {str(e)}'}), 500

@app.route('/session/<session_id>', methods=['GET'])
def get_session(session_id):
    """获取会话信息"""
    if session_id in sessions:
        session = sessions[session_id].copy()
        # 不返回base64数据，减少传输量
        if 'image_base64' in session:
            del session['image_base64']
        return jsonify({
            'success': True,
            'session': session
        })
    else:
        return jsonify({'error': '会话不存在'}), 404

@app.route('/health')
def health_check():
    try:
        response = requests.get(API_URL.replace('/v1/chat/completions', '/health'), timeout=5)
        api_status = response.status_code == 200
    except:
        api_status = False
    
    return jsonify({
        'status': 'healthy',
        'api_available': api_status
    })

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
