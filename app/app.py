import os
import base64
from io import BytesIO
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from flask import Flask, render_template, request, session, flash
from PIL import Image, ImageDraw
import random
import string
from datetime import datetime

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-secret-key-123')
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024  # 5MB максимальный размер
app.config['UPLOAD_FOLDER'] = 'static/uploads'

# Создаем папку для загрузок
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

def generate_captcha():
    """Генерация простой капчи"""
    captcha_text = ''.join(random.choices(string.ascii_uppercase + string.digits, k=5))
    session['captcha'] = captcha_text
    session['captcha_created'] = datetime.now().timestamp()
    return captcha_text

def get_current_captcha():
    """Получение текущей капчи из сессии"""
    captcha = session.get('captcha')
    captcha_time = session.get('captcha_created', 0)

    # Если капча устарела (старше 10 минут), генерируем новую
    if not captcha or (datetime.now().timestamp() - captcha_time > 600):
        captcha = generate_captcha()

    return captcha

def verify_captcha(user_input, session_obj=None):
    """Проверка капчи"""
    # Используем переданную сессию или текущую сессию из контекста
    if session_obj is None:
        from flask import session as flask_session
        session_to_use = flask_session
    else:
        session_to_use = session_obj

    captcha = session_to_use.get('captcha', '')

    # Очищаем капчу после проверки (если она есть)
    if 'captcha' in session_to_use:
        session_to_use.pop('captcha', None)
    if 'captcha_created' in session_to_use:
        session_to_use.pop('captcha_created', None)

    return user_input.upper() == captcha.upper()

def add_border(image, border_width, border_color):
    """Добавление рамки к изображению"""
    # Если цвет задан в формате RGB
    if isinstance(border_color, str) and border_color.startswith('#'):
        border_color = tuple(int(border_color[i:i + 2], 16) for i in (1, 3, 5))

    width, height = image.size
    new_width = width + 2 * border_width
    new_height = height + 2 * border_width

    # Создаем новое изображение с рамкой
    bordered_image = Image.new('RGB', (new_width, new_height), border_color)
    bordered_image.paste(image, (border_width, border_width))

    return bordered_image

def create_color_histogram(image):
    """Создание гистограммы распределения цветов"""
    # Преобразуем изображение в RGB если необходимо
    if image.mode != 'RGB':
        image = image.convert('RGB')

    # Получаем данные пикселей
    pixels = list(image.getdata())

    # Разделяем на каналы
    r_values = [p[0] for p in pixels]
    g_values = [p[1] for p in pixels]
    b_values = [p[2] for p in pixels]

    # Создаем график
    plt.figure(figsize=(10, 6))
    plt.hist(r_values, bins=50, alpha=0.5, color='red', label='Red', density=True)
    plt.hist(g_values, bins=50, alpha=0.5, color='green', label='Green', density=True)
    plt.hist(b_values, bins=50, alpha=0.5, color='blue', label='Blue', density=True)

    plt.title('Color Distribution Histogram')
    plt.xlabel('Color Intensity')
    plt.ylabel('Frequency')
    plt.legend()
    plt.grid(True, alpha=0.3)

    # Сохраняем график в буфер
    buf = BytesIO()
    plt.savefig(buf, format='png', dpi=100, bbox_inches='tight')
    plt.close()
    buf.seek(0)

    # Кодируем в base64 для отображения в HTML
    img_str = base64.b64encode(buf.getvalue()).decode('utf-8')
    return f"data:image/png;base64,{img_str}"

@app.route('/', methods=['GET', 'POST'])
def index():
    # Генерируем новую капчу только если ее нет в сессии
    if 'captcha' not in session:
        captcha_text = generate_captcha()
    else:
        captcha_text = session.get('captcha')

    result_image = None
    histogram_image = None
    error = None

    if request.method == 'POST':
        # Проверяем капчу
        user_captcha = request.form.get('captcha', '').strip()
        if not verify_captcha(user_captcha):
            error = "Неверно введена капча! Попробуйте еще раз."
            flash(error, 'danger')
            # Генерируем новую капчу после неудачной попытки
            captcha_text = generate_captcha()
            return render_template('index.html',
                                   captcha_text=captcha_text,
                                   result_image=result_image,
                                   histogram_image=histogram_image,
                                   error=error)

        # Проверяем загружен ли файл
        if 'image' not in request.files:
            error = "Файл не выбран!"
            flash(error, 'danger')
            captcha_text = generate_captcha()
            return render_template('index.html',
                                   captcha_text=captcha_text,
                                   result_image=result_image,
                                   histogram_image=histogram_image,
                                   error=error)

        file = request.files['image']

        if file.filename == '':
            error = "Файл не выбран!"
            flash(error, 'danger')
            captcha_text = generate_captcha()
            return render_template('index.html',
                                   captcha_text=captcha_text,
                                   result_image=result_image,
                                   histogram_image=histogram_image,
                                   error=error)

        # Проверяем расширение файла
        allowed_extensions = {'png', 'jpg', 'jpeg', 'gif', 'bmp'}
        if not '.' in file.filename or \
                file.filename.rsplit('.', 1)[1].lower() not in allowed_extensions:
            error = "Недопустимый формат файла! Разрешенные форматы: PNG, JPG, JPEG, GIF, BMP"
            flash(error, 'danger')
            captcha_text = generate_captcha()
            return render_template('index.html',
                                   captcha_text=captcha_text,
                                   result_image=result_image,
                                   histogram_image=histogram_image,
                                   error=error)

        try:
            # Получаем параметры из формы
            border_width = int(request.form.get('border_width', 20))
            border_color = request.form.get('border_color', '#FF0000')

            # Ограничиваем максимальную ширину рамки
            if border_width > 200:
                border_width = 200
            elif border_width < 1:
                border_width = 1

            # Открываем изображение
            image = Image.open(file.stream)

            # Ограничиваем максимальный размер изображения
            max_size = 2000
            if image.width > max_size or image.height > max_size:
                ratio = min(max_size / image.width, max_size / image.height)
                new_size = (int(image.width * ratio), int(image.height * ratio))
                image = image.resize(new_size, Image.Resampling.LANCZOS)

            # Создаем гистограмму оригинального изображения
            histogram_image = create_color_histogram(image)

            # Добавляем рамку
            bordered_image = add_border(image, border_width, border_color)

            # Сохраняем результат
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            result_filename = f'result_{timestamp}.png'
            result_path = os.path.join(app.config['UPLOAD_FOLDER'], result_filename)
            bordered_image.save(result_path, 'PNG')

            # Для отображения в шаблоне
            result_image = f'uploads/{result_filename}'

            flash('Обработка завершена успешно!', 'success')
            # Генерируем новую капчу после успешной обработки
            captcha_text = generate_captcha()

        except ValueError as e:
            error = f"Ошибка в параметрах: {str(e)}"
            flash(error, 'danger')
            captcha_text = generate_captcha()
        except Exception as e:
            error = f"Ошибка при обработке изображения: {str(e)}"
            flash(error, 'danger')
            captcha_text = generate_captcha()

    return render_template('index.html',
                           captcha_text=captcha_text,
                           result_image=result_image,
                           histogram_image=histogram_image,
                           error=error)

@app.route('/refresh-captcha', methods=['POST'])
def refresh_captcha():
    """Обновление капчи через AJAX"""
    captcha_text = generate_captcha()
    return {'captcha': captcha_text}

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)