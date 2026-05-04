# run.py - ФІНАЛЬНА ВЕРСІЯ (з доданою моделлю BookingService та клієнтським замовленням послуг)

from flask import Flask, render_template, redirect, url_for, request, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, date
from decimal import Decimal
from functools import wraps 
import os
from sqlalchemy import func, and_

# --- 1. ІНІЦІАЛІЗАЦІЯ ДОДАТКУ ---

app = Flask(__name__)
app.config['SECRET_KEY'] = 'ТВІЙ_ДУЖЕ_СЕКРЕТНИЙ_КЛЮЧ_ДЛЯ_КУРСОВОЇ' 

# URI PostgreSQL: використовуємо ваші фінальні робочі дані
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get(
    'DATABASE_URL', 
    'postgresql://tonia222:2006@localhost:5432/hotel_db' 
)
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login' 
login_manager.login_message = 'Будь ласка, увійдіть, щоб отримати доступ.'

# --- 2. МОДЕЛІ ДАНИХ (Models) ---

# Модель User (для персоналу: Менеджер, Ресепціоніст)
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False) 
    role = db.Column(db.String(20)) 

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password) 

    def get_id(self):
        return f"user_{self.id}" 

# Модель Client (для гостей, які бронюють)
class Client(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False) 
    
    bookings = db.relationship('Booking', backref='client', lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def get_id(self):
        return f"client_{self.id}" 
        
@login_manager.user_loader
def load_user(user_id):
    if user_id.startswith('user_'):
        return User.query.get(int(user_id[5:]))
    elif user_id.startswith('client_'):
        return Client.query.get(int(user_id[7:]))
    return None

# Модель Room (Номер)
class Room(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(10), unique=True, nullable=False)
    category = db.Column(db.String(50), nullable=False) 
    price_per_night = db.Column(db.Numeric(10, 2), nullable=False)
    status = db.Column(db.String(20), default='Вільний') 
    
    bookings = db.relationship('Booking', backref='room', lazy=True)

# Модель Booking (Бронювання)
class Booking(db.Model):
    __tablename__ = 'booking'
    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.Integer, db.ForeignKey('client.id'), nullable=False)
    room_id = db.Column(db.Integer, db.ForeignKey('room.id'), nullable=False)
    date_from = db.Column(db.Date, nullable=False)
    date_to = db.Column(db.Date, nullable=False)
    total_price = db.Column(db.Numeric(10, 2), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_checked_in = db.Column(db.Boolean, default=False)
    is_completed = db.Column(db.Boolean, default=False)
    
    # Зв'язок з замовленими послугами
    ordered_services = db.relationship('BookingService', backref='parent_booking', lazy=True)


# НОВА ТАБЛИЦЯ: Зв'язок між Бронюванням та Послугами (Багато-до-Багатьох)
class BookingService(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey('booking.id'), nullable=False)
    service_id = db.Column(db.Integer, db.ForeignKey('service.id'), nullable=False)
    quantity = db.Column(db.Integer, default=1)
    price_at_order = db.Column(db.Numeric(10, 2), nullable=False)

    booking = db.relationship('Booking', backref=db.backref('services_link', cascade="all, delete-orphan"))
    service = db.relationship('Service', backref='booking_link')


# Модель Invoice (Рахунок) - для фінальної оплати
class Invoice(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(db.Integer, db.ForeignKey('booking.id'), nullable=False)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    paid = db.Column(db.Boolean, default=False)
    date_issued = db.Column(db.Date, default=date.today) 
    
    booking = db.relationship('Booking', backref='invoice', uselist=False)

# Модель Service (Послуга) - для каталогу додаткових послуг
class Service(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(255))
    price = db.Column(db.Numeric(10, 2), nullable=False)
    
# --- 3. ДОПОМІЖНІ ФУНКЦІЇ ТА ДЕКОРАТОРИ ---

def is_room_available(room_id, date_from, date_to, current_booking_id=None):
    # Перевіряє конфлікти з активними бронюваннями (не завершеними)
    query = Booking.query.filter(
        Booking.room_id == room_id,
        Booking.is_completed == False, 
        Booking.date_from < date_to,
        Booking.date_to > date_from
    )
    
    if current_booking_id is not None:
        query = query.filter(Booking.id != current_booking_id)

    return query.count() == 0

# Helper to check if the user is staff (Receptionist or Manager)
def is_staff(user):
    return user.is_authenticated and user.role in ['Ресепціоніст', 'Менеджер']

# Helper and Decorator for Manager-only access
def is_manager(user):
    return user.is_authenticated and user.role == 'Менеджер'

def manager_required(func):
    """ Декоратор для обмеження доступу тільки Менеджером. """
    @wraps(func)
    def decorated_view(*args, **kwargs):
        if not is_manager(current_user):
            flash('Доступ заборонено. Тільки для Менеджера.', 'danger')
            return redirect(url_for('login'))
        return func(*args, **kwargs)
    return decorated_view

# --- 4. МАРШРУТИ АВТЕНТИФІКАЦІЇ ТА АВТОРИЗАЦІЇ ---

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        if current_user.get_id().startswith('client'):
            return redirect(url_for('index'))
        else:
            return redirect(url_for('admin_dashboard'))

    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        
        user = User.query.filter_by(email=email).first()
        if user and user.check_password(password):
            login_user(user)
            flash('Успішний вхід як персонал!', 'success')
            return redirect(url_for('admin_dashboard'))

        client = Client.query.filter_by(email=email).first()
        if client and client.check_password(password):
            login_user(client)
            flash('Успішний вхід як клієнт!', 'success')
            return redirect(url_for('index'))

        flash('Невірний email або пароль.', 'danger')
        return redirect(url_for('login'))

    return render_template('auth.html', form_type='login')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('index'))

    if request.method == 'POST':
        full_name = request.form.get('full_name')
        email = request.form.get('email')
        password = request.form.get('password')

        if Client.query.filter_by(email=email).first() or User.query.filter_by(email=email).first():
            flash('Користувач з таким email вже існує.', 'danger')
            return redirect(url_for('register'))

        try:
            new_client = Client(full_name=full_name, email=email)
            new_client.set_password(password)
            db.session.add(new_client)
            db.session.commit()
            
            login_user(new_client)
            flash('Реєстрація успішна! Ласкаво просимо!', 'success')
            return redirect(url_for('index'))
            
        except Exception as e:
            db.session.rollback() 
            flash(f'Помилка реєстрації. Перевірте введені дані. ({e})', 'danger')
            return redirect(url_for('register')) 

    return render_template('auth.html', form_type='register')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Ви вийшли з системи.', 'info')
    return redirect(url_for('index'))

# --- 5. МАРШРУТИ КЛІЄНТА (Бронювання) ---

@app.route('/')
def index():
    """ Статична головна сторінка. """
    return render_template('index.html')


@app.route('/book', methods=['GET', 'POST']) 
@login_required 
def booking_page():
    """ Сторінка, що об'єднує пошук та відображення доступних номерів. """
    
    # Захист від персоналу
    if current_user.get_id().startswith('user'):
        flash('Персонал не має доступу до клієнтського бронювання.', 'danger')
        return redirect(url_for('admin_dashboard'))

    available_categories = []
    
    # Виправлено проблему "Е, Л, З"
    categories_query = db.session.query(Room.category).distinct().all()
    categories = [cat[0] for cat in categories_query]
    
    # ПРИМІТКА: Використовуємо ваш файл room_search.html
    TEMPLATE_NAME = 'room_search.html'
    
    date_from_str = request.args.get('date_from') or request.form.get('date_from') or ''
    date_to_str = request.args.get('date_to') or request.form.get('date_to') or ''
    category_filter = request.args.get('category') or request.form.get('category') or 'all'
    
    # Якщо дані для пошуку були надіслані (GET з URL або POST з форми)
    if (request.method == 'POST') or (date_from_str and date_to_str):
        
        if not date_from_str or not date_to_str:
            flash('Будь ласка, вкажіть дати заїзду та виїзду.', 'danger')
        else:
            try:
                date_from = datetime.strptime(date_from_str, '%Y-%m-%d').date()
                date_to = datetime.strptime(date_to_str, '%Y-%m-%d').date()
            except ValueError:
                flash('Невірний формат дати.', 'danger')
                return render_template(TEMPLATE_NAME, rooms=available_categories, categories=categories)
                
            if date_from >= date_to:
                flash('Дата виїзду має бути пізнішою за дату заїзду.', 'danger')
            elif date_from < date.today():
                flash('Не можна забронювати номер на минулу дату.', 'danger')
            else:
                # 1. Знаходимо ID зайнятих номерів
                conflicting_bookings = Booking.query.with_entities(Booking.room_id).filter(
                    Booking.is_completed == False,
                    Booking.date_from < date_to,
                    Booking.date_to > date_from
                ).distinct().all()
                booked_room_ids = [r[0] for r in conflicting_bookings]
                
                # 2. Вибираємо доступні номери
                available_rooms_query = Room.query.filter(
                    ~Room.id.in_(booked_room_ids)
                )
                
                # ФІЛЬТРАЦІЯ ЗА КАТЕГОРІЄЮ
                if category_filter != 'all':
                    available_rooms_query = available_rooms_query.filter(Room.category == category_filter)
                    
                # 3. ГРУПУЄМО ЗА КАТЕГОРІЄЮ
                available_categories = available_rooms_query.with_entities(
                    Room.category,
                    Room.price_per_night,
                    func.count(Room.id).label('count')
                ).group_by(Room.category, Room.price_per_night).all()

                
                if not available_categories:
                    flash('На жаль, за вашими критеріями вільних номерів немає.', 'info')
                else:
                    flash(f'Знайдено {sum(c[2] for c in available_categories)} вільних номерів у {len(available_categories)} категоріях.', 'success')
            
    return render_template(TEMPLATE_NAME, 
                           rooms=available_categories, 
                           categories=categories, 
                           date_from=date_from_str, 
                           date_to=date_to_str,
                           category_filter=category_filter)


@app.route('/create_booking', methods=['POST']) 
@login_required 
def create_booking():
    """Створення бронювання, знаходячи перший вільний номер у вибраній категорії."""
    if not current_user.get_id().startswith('client'):
        flash("Лише клієнти можуть бронювати номери.", 'danger')
        return redirect(url_for('booking_page')) 

    date_from_str = request.form.get('date_from')
    date_to_str = request.form.get('date_to')
    category_name = request.form.get('category')
    
    try:
        date_from = datetime.strptime(date_from_str, '%Y-%m-%d').date()
        date_to = datetime.strptime(date_to_str, '%Y-%m-%d').date()
    except ValueError:
        flash('Некоректний формат дати.', 'danger')
        return redirect(url_for('booking_page'))

    # 1. Знайти перший доступний номер у цій категорії на ці дати
    conflicting_bookings = Booking.query.with_entities(Booking.room_id).filter(
        Booking.is_completed == False,
        Booking.date_from < date_to,
        Booking.date_to > date_from
    ).distinct().all()
    booked_room_ids = [r[0] for r in conflicting_bookings]
    
    room = Room.query.filter(
        Room.category == category_name,
        ~Room.id.in_(booked_room_ids)
    ).first()
    
    if not room:
        flash(f'Вибачте, номер у категорії "{category_name}" щойно став недоступним.', 'danger')
        return redirect(url_for('booking_page', date_from=date_from_str, date_to=date_to_str, category=category_name))

    # 2. Розрахунок та створення бронювання
    days = (date_to - date_from).days
    total_price = room.price_per_night * days

    new_booking = Booking(
        client_id=int(current_user.get_id()[7:]),
        room_id=room.id, 
        date_from=date_from,
        date_to=date_to,
        total_price=total_price,
    )
    
    db.session.add(new_booking)
    db.session.commit()
    
    flash(f'Бронювання номера "{room.number}" (Категорія: {category_name}) успішно створено на суму {total_price} грн!', 'success')
    return redirect(url_for('view_bookings'))

@app.route('/my_bookings')
@login_required
def view_bookings():
    if not current_user.get_id().startswith('client'):
        flash('У вас немає дозволу на доступ до цієї сторінки.', 'danger')
        return redirect(url_for('index'))
    
    client_id = int(current_user.get_id()[7:])
    bookings = Booking.query.filter_by(client_id=client_id).order_by(Booking.date_from.desc()).all()
    
    return render_template('client_bookings.html', bookings=bookings)


@app.route('/services')
@login_required
def view_services():
    """ Показує клієнту каталог доступних послуг. """
    if current_user.get_id().startswith('user'):
        flash('Персонал не має доступу до клієнтського замовлення послуг.', 'danger')
        return redirect(url_for('admin_dashboard'))
        
    services = Service.query.all()
    
    # Знаходимо активне бронювання, щоб клієнт міг додати до нього послугу
    active_booking = Booking.query.filter(
        Booking.client_id == int(current_user.get_id()[7:]),
        Booking.is_completed == False,
        Booking.is_checked_in == False # Тільки майбутні або очікувані бронювання
    ).order_by(Booking.date_from.asc()).first()
    
    return render_template('client_services.html', services=services, active_booking=active_booking)


@app.route('/add_service_to_booking/<int:service_id>', methods=['POST'])
@login_required
def add_service_to_booking(service_id):
    """ Логіка додавання вибраної послуги до активного бронювання клієнта. """
    if not current_user.get_id().startswith('client'):
        flash("Лише клієнти можуть замовляти послуги.", 'danger')
        return redirect(url_for('view_services')) 

    service = Service.query.get_or_404(service_id)
    
    active_booking = Booking.query.filter(
        Booking.client_id == int(current_user.get_id()[7:]),
        Booking.is_completed == False,
        Booking.is_checked_in == False 
    ).order_by(Booking.date_from.asc()).first()
    
    if not active_booking:
        flash("Ви не маєте активного бронювання, до якого можна додати послугу.", 'danger')
        return redirect(url_for('view_services'))

    # Створення зв'язку
    new_link = BookingService(
        booking_id=active_booking.id,
        service_id=service.id,
        price_at_order=service.price,
        quantity=1 
    )
    
    # Оновлення загальної вартості бронювання
    active_booking.total_price = active_booking.total_price or Decimal(0.00)
    active_booking.total_price += service.price 
    
    db.session.add(new_link)
    db.session.commit()
    
    flash(f'Послуга "{service.name}" успішно додана до Вашого бронювання №{active_booking.id}.', 'success')
    return redirect(url_for('view_services'))


# --- 6. МАРШРУТИ АДМІНІСТРАТОРА/ПЕРСОНАЛУ ---

@app.route('/admin_dashboard')
@login_required
def admin_dashboard():
    if not is_staff(current_user):
        flash('Доступ заборонено.', 'danger')
        return redirect(url_for('index'))
        
    today = date.today()
    
    # Бронювання на сьогодні (Check-in)
    check_in_list = Booking.query.filter(
        Booking.date_from == today,
        Booking.is_checked_in == False,
        Booking.is_completed == False
    ).order_by(Booking.date_from).all()
    
    # Бронювання на сьогодні (Check-out)
    check_out_list = Booking.query.filter(
        Booking.date_to <= today,
        Booking.is_checked_in == True, 
        Booking.is_completed == False
    ).order_by(Booking.date_to).all()

    # --- ДОДАНІ ЗАПИТИ ДЛЯ ПОВНОЇ ВИДИМОСТІ БРОНЮВАНЬ ---
    
    # Усі МАЙБУТНІ бронювання (дата заїзду пізніше, ніж сьогодні)
    future_bookings = Booking.query.filter(
        Booking.date_from > today,
        Booking.is_completed == False
    ).order_by(Booking.date_from).all()

    # Усі АКТИВНІ заселені (checked_in), але ще не completed
    active_checked_in = Booking.query.filter(
        Booking.is_checked_in == True,
        Booking.is_completed == False,
        Booking.date_to > today # Ті, хто ще не виїхав
    ).order_by(Booking.date_to).all()
    # --------------------------------------------------
    
    # Статус номерного фонду
    rooms_status = {
        'total': Room.query.count(),
        'available': Room.query.filter_by(status='Вільний').count(),
        'occupied': Room.query.filter_by(status='Зайнятий').count()
    }
    
    return render_template('admin_dashboard.html', 
                            check_in_list=check_in_list, 
                            check_out_list=check_out_list, 
                            future_bookings=future_bookings, 
                            active_checked_in=active_checked_in, 
                            rooms_status=rooms_status) 

# --- МАРШРУТИ ДЛЯ МЕНЕДЖЕРА: КЕРУВАННЯ НОМЕРАМИ (CRUD) ---

@app.route('/admin/manage_rooms')
@login_required
@manager_required
def manage_rooms():
    """ Сторінка для керування номерами готелю (CRUD список). """
    rooms = Room.query.all()
    categories = [cat[0] for cat in db.session.query(Room.category).distinct().all()]
    
    return render_template('manage_rooms.html', rooms=rooms, categories=categories)


@app.route('/admin/add_room', methods=['GET', 'POST'])
@login_required
@manager_required
def add_room():
    """ Додавання нового номера. """
    categories = [cat[0] for cat in db.session.query(Room.category).distinct().all()]
    if request.method == 'POST':
        try:
            number = request.form.get('number')
            category = request.form.get('category')
            price_per_night = Decimal(request.form.get('price_per_night'))
        except Exception:
            flash('Некоректні дані форми.', 'danger')
            return redirect(url_for('add_room'))
        
        if Room.query.filter_by(number=number).first():
            flash(f'Номер {number} вже існує!', 'danger')
            return redirect(url_for('add_room'))
            
        new_room = Room(
            number=number,
            category=category,
            price_per_night=price_per_night,
            status='Вільний' 
        )
        db.session.add(new_room)
        db.session.commit()
        flash(f'Номер {number} ({category}) успішно додано!', 'success')
        return redirect(url_for('manage_rooms'))
    
    return render_template('add_edit_room.html', categories=categories, form_title='Додати Новий Номер', room=None)


@app.route('/admin/edit_room/<int:room_id>', methods=['GET', 'POST'])
@login_required
@manager_required
def edit_room(room_id):
    """ Редагування існуючого номера. """
    room = Room.query.get_or_404(room_id)
    categories = [cat[0] for cat in db.session.query(Room.category).distinct().all()]
    
    if request.method == 'POST':
        try:
            room.number = request.form.get('number')
            room.category = request.form.get('category')
            room.price_per_night = Decimal(request.form.get('price_per_night'))
            room.status = request.form.get('status')
        except Exception:
             flash('Некоректні дані форми.', 'danger')
             return redirect(url_for('edit_room', room_id=room_id))
        
        if Room.query.filter(and_(Room.number == room.number, Room.id != room_id)).first():
            flash(f'Номер {room.number} вже існує!', 'danger')
            return redirect(url_for('edit_room', room_id=room_id))
            
        db.session.commit()
        flash(f'Дані номера {room.number} успішно оновлено!', 'success')
        return redirect(url_for('manage_rooms'))
        
    return render_template('add_edit_room.html', categories=categories, form_title=f'Редагувати Номер {room.number}', room=room)


@app.route('/admin/delete_room/<int:room_id>', methods=['POST'])
@login_required
@manager_required
def delete_room(room_id):
    """ Видалення номера. """
    room = Room.query.get_or_404(room_id)
    
    if Booking.query.filter(and_(Booking.room_id == room_id, Booking.is_completed == False)).first():
        flash(f'Неможливо видалити номер {room.number}. Він має активні або майбутні бронювання!', 'danger')
    else:
        db.session.delete(room)
        db.session.commit()
        flash(f'Номер {room.number} успішно видалено.', 'success')
        
    return redirect(url_for('manage_rooms'))


# --- МАРШРУТИ ДЛЯ МЕНЕДЖЕРА: КЕРУВАННЯ ПОСЛУГАМИ (CRUD) ---

@app.route('/admin/manage_services')
@login_required
@manager_required
def manage_services():
    """ Сторінка для керування послугами готелю. """
    services = Service.query.all()
    return render_template('manage_services.html', services=services)

@app.route('/admin/add_service', methods=['GET', 'POST'])
@login_required
@manager_required
def add_service():
    """ Додавання нової послуги. """
    if request.method == 'POST':
        try:
            name = request.form.get('name')
            price = Decimal(request.form.get('price'))
            description = request.form.get('description')
        except Exception:
            flash('Некоректні дані форми.', 'danger')
            return redirect(url_for('add_service'))
        
        new_service = Service(
            name=name,
            price=price,
            description=description
        )
        db.session.add(new_service)
        db.session.commit()
        flash(f'Послуга "{name}" успішно додана!', 'success')
        return redirect(url_for('manage_services'))
    
    return render_template('add_edit_service.html', form_title='Додати Нову Послугу', service=None)

@app.route('/admin/edit_service/<int:service_id>', methods=['GET', 'POST'])
@login_required
@manager_required
def edit_service(service_id):
    """ Редагування існуючої послуги. """
    service = Service.query.get_or_404(service_id)
    
    if request.method == 'POST':
        try:
            service.name = request.form.get('name')
            service.price = Decimal(request.form.get('price'))
            service.description = request.form.get('description')
        except Exception:
             flash('Некоректні дані форми.', 'danger')
             return redirect(url_for('edit_service', service_id=service_id))
            
        db.session.commit()
        flash(f'Дані послуги "{service.name}" успішно оновлено!', 'success')
        return redirect(url_for('manage_services'))
        
    return render_template('add_edit_service.html', form_title=f'Редагувати Послугу "{service.name}"', service=service)

@app.route('/admin/delete_service/<int:service_id>', methods=['POST'])
@login_required
@manager_required
def delete_service(service_id):
    """ Видалення послуги. """
    service = Service.query.get_or_404(service_id)
    service_name = service.name
    
    db.session.delete(service)
    db.session.commit()
    flash(f'Послуга "{service_name}" успішно видалена.', 'success')
        
    return redirect(url_for('manage_services'))


# --- МАРШРУТИ ДЛЯ РЕСЕПЦІОНІСТА (Check-in/Check-out) ---

@app.route('/check_in/<int:booking_id>', methods=['POST'])
@login_required
def check_in(booking_id):
    if not is_staff(current_user):
        flash('Недостатньо прав для доступу.', 'danger')
        return redirect(url_for('index'))

    booking = Booking.query.get_or_404(booking_id)
    room = Room.query.get_or_404(booking.room_id)
    
    if booking.is_checked_in:
        flash(f"Клієнт {booking.client.full_name} вже заселений.", 'info')
        return redirect(url_for('admin_dashboard'))
        
    booking.is_checked_in = True
    room.status = 'Зайнятий' 
    
    db.session.commit()
    
    flash(f"Клієнт {booking.client.full_name} успішно заселений у номер {room.number}. Статус номера змінено на 'Зайнятий'.", 'success')
    return redirect(url_for('admin_dashboard'))

@app.route('/check_out/<int:booking_id>', methods=['POST'])
@login_required
def check_out(booking_id):
    if not is_staff(current_user):
        flash('Недостатньо прав для доступу.', 'danger')
        return redirect(url_for('index'))

    booking = Booking.query.get_or_404(booking_id)
    room = Room.query.get_or_404(booking.room_id)
    
    if booking.is_completed:
        flash(f"Бронювання {booking.id} вже завершено.", 'info')
        return redirect(url_for('admin_dashboard'))

    # 1. Формування рахунку про сплату номеру
    if not booking.invoice:
        # ПРИМІТКА: Ми використовуємо booking.total_price, яка включає послуги!
        invoice = Invoice(
            booking_id=booking.id, 
            amount=booking.total_price, 
            paid=True, 
            date_issued=date.today()
        )
        db.session.add(invoice)

    # 2. Оновлення статусу бронювання
    booking.is_completed = True
    booking.is_checked_in = False
    
    # 3. Статус номеру оновлюється на вільний
    room.status = 'Вільний' 
    
    db.session.commit()
    
    flash(f"Виселення клієнта {booking.client.full_name} успішне. Сформовано рахунок на {booking.total_price} грн. Номер {room.number} вільний.", 'success')
    return redirect(url_for('admin_dashboard'))


# --- 7. ЗАПУСК ДОДАТКУ ТА ТЕСТОВІ ДАНІ ---

if __name__ == '__main__':
    with app.app_context():
        # СТВОРЕННЯ ТАБЛИЦЬ
        db.create_all() 
        print("База даних і таблиці створені!")
        
        # Створення тестових даних (Персонал, Номери, Послуги)
        if not User.query.first():
            # Персонал
            admin = User(full_name='Анна Синько', email='admin@hotel.com', role='Менеджер')
            admin.set_password('123456')
            db.session.add(admin)
            
            vasyl = User(full_name='Василь Перепелиця', email='vasyl@hotel.com', role='Менеджер')
            vasyl.set_password('elina555')
            db.session.add(vasyl)
            
            taras = User(full_name='Тарас Шевченко', email='taras@gmail.com', role='Менеджер')
            taras.set_password('kobzar')
            db.session.add(taras)
            
            receptionist = User(full_name='Олена Смірна', email='reception@hotel.com', role='Ресепціоніст')
            receptionist.set_password('pass123')
            db.session.add(receptionist)
            
            print("Тестові користувачі персоналу створені.")

            if not Room.query.first():
                # Номери
                rooms_data = [
                    {'number': '101', 'category': 'Люкс', 'price': 1500.00, 'status': 'Вільний'},
                    {'number': '205', 'category': 'Звичайний', 'price': 800.00, 'status': 'Вільний'},
                    {'number': '303', 'category': 'Економ', 'price': 500.00, 'status': 'Вільний'},
                    {'number': '401', 'category': 'Люкс', 'price': 1800.00, 'status': 'Зайнятий'},
                    {'number': '110', 'category': 'Звичайний', 'price': 950.00, 'status': 'Вільний'},
                ]
                for data in rooms_data:
                    room = Room(number=data['number'], category=data['category'], price_per_night=Decimal(data['price']), status=data['status'])
                    db.session.add(room)
                print("Тестові номери створені.")
            
            # --- ТЕСТОВІ ПОСЛУГИ СТВОРЮЮТЬСЯ ТУТ ---
            if not Service.query.first():
                # Послуги
                service1 = Service(name='Сніданок (повний)', price=250.00, description='Континентальний сніданок у номер.')
                db.session.add(service1)
                service2 = Service(name='Прання/Хімчистка', price=150.00, description='Експрес прання до 3 кг.')
                db.session.add(service2)
                print("Тестові послуги створені.")
            
        db.session.commit()
        
    app.run(debug=True)