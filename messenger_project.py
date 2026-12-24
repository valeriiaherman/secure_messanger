from flask import Flask,render_template,request,redirect,url_for,flash
from flask_wtf import FlaskForm 
from flask_wtf.csrf import CSRFProtect
from flask_login import login_required, current_user, login_user, logout_user 
from messenger_project_db import Session, Users, Friends, Messages
from flask_caching import Cache
from flask_login import LoginManager
import os
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)

app.config['SECRET_KEY'] = os.getenv('SECRET_KEY')
csrf = CSRFProtect(app)  # Активуємо захист від CSRF
class SecureForm(FlaskForm):
    pass

app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB
app.config['MAX_FORM_MEMORY_SIZE'] = 1024 * 1024  # 1MB
app.config['MAX_FORM_PARTS'] = 500

app.config['CACHE_TYPE'] = 'SimpleCache' 
app.config['CACHE_DEFAULT_TIMEOUT'] = 60 
cache = Cache(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

@login_manager.user_loader
def load_user(user_id):
    with Session() as session:
        user = session.query(Users).filter_by(id = user_id).first()
        if user:
            return user


def friends_page_key():
    return f"page_my_friends_{current_user.id}"


def requests_page_key():
    return f"page_friend_requests_{current_user.id}"

@app.route('/')
@app.route('/home')
@login_required  # перевіряє автентифікацію користувачів
def home():
    return render_template('index.html', username =current_user.nickname)

@app.route("/login", methods = ["GET","POST"])
def login():
    form = SecureForm()
    if request.method == 'POST':
        nickname = request.form['nickname']
        password = request.form['password']
        with Session() as session:
            user = session.query(Users).filter_by(nickname = nickname).first()
            if user and user.check_password(password):
                login_user(user)
                return redirect(url_for('home'))
            flash('Неправильний nickname або пароль!', 'danger')
    return render_template('login.html',form=form)

@app.route('/register', methods=['GET', 'POST'])
def register():
    form = SecureForm()
    if request.method == 'POST':
        nickname = request.form['nickname']
        email = request.form['email']
        password = request.form['password']

        with Session() as session:
            
            existing_user = session.query(Users).filter(
                (Users.nickname == nickname) | (Users.email == email)
            ).first()

            if existing_user:
                flash('Користувач з таким нікнеймом або email вже існує!', 'danger')
                return redirect(url_for('register'))

            
            new_user = Users(nickname=nickname, email=email)
            new_user.set_password(password)

            session.add(new_user)
            session.commit()

            flash('Реєстрація успішна! Тепер ви можете увійти.', 'success')
            return redirect(url_for('login'))

    return render_template('register.html',form=form)


@app.route("/search_friends", methods = ["GET","POST"])
@login_required
def search_friends():
    form = SecureForm()
    if request.method == 'POST':
        user_search_name = request.form['name']
        with Session() as session:
            search_user = session.query(Users).filter_by(nickname = user_search_name).first()
            if search_user:

                check_request1 = session.query(Friends).filter_by(sender = search_user.id, recipient = current_user.id).first()
                check_request2 = session.query(Friends).filter_by(sender= current_user.id, recipient=search_user.id).first()

                if not check_request1 and not check_request2:
                    new_friend_request = Friends(sender = current_user.id, recipient = search_user.id, status = False)
                    session.add(new_friend_request)
                    session.commit()

                    cache.delete(f"page_friend_requests_{search_user.id}")
                    flash("Запит на дружбу успішно надіслано!", 'success')
                else:
                    flash("Ви вже є друзями або між вами вже є активний запит на дружбу", 'danger')
            else:
                flash("Користувача з таким нікнеймом не знайдено", 'danger')
    return render_template("search_friends.html",form=form)


@app.route('/friend_requests')
@login_required
@cache.cached(timeout=60, key_prefix = requests_page_key)
def friend_requests():
    form = SecureForm()
    with Session() as session:
        all_friend_requests = session.query(Friends).filter_by(recipient = current_user.id, status = False).all()
        id_names_dict = {}
        for i in all_friend_requests:
            id_names_dict[i.sender_user.id] = i.sender_user.nickname
        return render_template('friend_requests.html', data = id_names_dict,form=form)

@app.route('/friend_requests_confirm', methods = ["POST"])
@login_required
def friend_requests_confirm():
    request_sende_id = request.form['id']
    with Session() as session:
        select_request = session.query(Friends).filter_by(sender=request_sende_id, recipient=current_user.id, status=False).first()
        if not select_request:
            return 'Сталася помилка при підтвердженні'

        if request.form['result'] == 'yes':
                select_request.status = True
                session.commit()

        elif request.form['result'] == 'no':
            session.delete(select_request)
            session.commit()
        else:
            return redirect(url_for('home'))
    return redirect(url_for("friend_requests"))


@app.route("/my_friends")
@login_required
@cache.cached(timeout=60, key_prefix = friends_page_key)
def my_friends():
    with Session() as session:
        all_friends1 = session.query(Friends).filter_by(sender = current_user.id, status=True).all()
        all_friends2 = session.query(Friends).filter_by(recipient=current_user.id, status=True).all()
        friend_names = []
        for i in all_friends1:
            friend_names.append(i.recipient_user.nickname)
        for i in all_friends2:
            friend_names.append(i.sender_user.nickname)
        return render_template("my_friends.html", data=friend_names)



@app.route('/create_message/<string:user_name>', methods = ["GET","POST"])
@login_required
def create_message(user_name):
    form = SecureForm()
    if request.method == 'POST':
        message_text = request.form["text"]
        with Session() as session:
            user_recipient = session.query(Users).filter_by(nickname = user_name).first()
            if not user_recipient:
                flash('Отримувача не знайдено','danger')
                return render_template('create_message.html',form=form)

            check_request1 = session.query(Friends).filter_by(sender=user_recipient.id, recipient=current_user.id, status=True).first()
            check_request2 = session.query(Friends).filter_by(sender=current_user.id, recipient=user_recipient.id, status = True).first()
            if check_request1 or check_request2:
                new_message = Messages(sender = current_user.id, recipient=user_recipient.id, message_text = message_text)
                session.add(new_message)
                session.commit()
                flash("Повідомлення надіслано!","success")
            else:
                flash("Отримувача не являється другом", "danger")
                return render_template('create_message.html',form=form)
    return render_template('create_message.html',form=form)


@app.route("/new_messages")
@login_required
def new_messages():
    with Session() as session:
        new_messages = session.query(Messages).filter_by(recipient =current_user.id, status_check=False ).all()
        messages_data = []
        for i in new_messages:
            messages_data.append((i.sender_user.nickname, i.message_text))
            i.status_check = True
        session.commit()
        return render_template('new_messages.html', data = messages_data)


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))


if __name__ == '__main__':
    app.run(debug=True,port=5002)
