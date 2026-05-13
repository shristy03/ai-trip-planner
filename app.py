from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from groq import Groq
import requests
import json
import os

app = Flask(__name__)
app.secret_key = "tripplanner123"
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///trips.db"

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"

client = Groq(api_key=os.environ.get("GROQ_API_KEY"))
UNSPLASH_ACCESS_KEY = os.environ.get("UNSPLASH_ACCESS_KEY")

# ─── Database Models ───────────────────────────────────────

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    trips = db.relationship("Trip", backref="user", lazy=True)

class Trip(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    destination = db.Column(db.String(100), nullable=False)
    days = db.Column(db.String(10), nullable=False)
    budget = db.Column(db.String(100), nullable=False)
    travel_style = db.Column(db.String(50), nullable=False)
    itinerary = db.Column(db.Text, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# ─── Helper Functions ──────────────────────────────────────

def get_image(place):
    try:
        url = "https://api.unsplash.com/search/photos"
        params = {
            "query": place + " travel",
            "client_id": UNSPLASH_ACCESS_KEY,
            "per_page": 1
        }
        response = requests.get(url, params=params)
        data = response.json()
        if "results" in data and data["results"]:
            photo = data["results"][0]
            return {
                "url": photo["urls"]["regular"],
                "photographer": photo["user"]["name"]
            }
        return None
    except Exception:
        return None

# ─── Routes ───────────────────────────────────────────────

@app.route("/")
def home():
    if current_user.is_authenticated:
        return redirect(url_for("plan"))
    return redirect(url_for("login"))

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"]
        user = User.query.filter_by(email=email).first()
        if user and check_password_hash(user.password, password):
            login_user(user)
            return redirect(url_for("plan"))
        flash("Invalid email or password!")
    return render_template("login.html")

@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        name = request.form["name"]
        email = request.form["email"]
        password = request.form["password"]
        existing_user = User.query.filter_by(email=email).first()
        if existing_user:
            flash("Email already registered! Please login.")
            return redirect(url_for("login"))
        hashed_password = generate_password_hash(password)
        new_user = User(name=name, email=email, password=hashed_password)
        db.session.add(new_user)
        db.session.commit()
        login_user(new_user)
        return redirect(url_for("plan"))
    return render_template("signup.html")

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))

@app.route("/plan")
@login_required
def plan():
    return render_template("index.html")

@app.route("/dashboard")
@login_required
def dashboard():
    trips = Trip.query.filter_by(user_id=current_user.id).all()
    return render_template("dashboard.html", trips=trips)

@app.route("/generate", methods=["POST"])
@login_required
def generate():
    destination = request.form["destination"]
    days = request.form["days"]
    budget = request.form["budget"]
    travel_style = request.form["travel_style"]

    prompt = f"""Create a detailed {days} day trip itinerary for {destination}.
Budget: {budget}
Travel Style: {travel_style}

Return ONLY a JSON array like this, nothing else:
[
  {{
    "day": 1,
    "highlight": "main place or attraction for this day",
    "morning": ["activity 1 - description", "activity 2 - description"],
    "afternoon": ["activity 1 - description", "activity 2 - description"],
    "evening": ["activity 1 - description", "activity 2 - description"],
    "food": ["restaurant/dish 1 - description", "restaurant/dish 2 - description"],
    "costs": ["item 1 - cost", "item 2 - cost"],
    "tips": ["tip 1", "tip 2"]
  }}
]
Return only the JSON array. No extra text."""

    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}]
    )

    raw = response.choices[0].message.content
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    raw = raw.strip()

    itinerary = json.loads(raw)

    for day in itinerary:
        image = get_image(day["highlight"] + " " + destination)
        day["image"] = image

    # Save trip to database
    new_trip = Trip(
        destination=destination,
        days=days,
        budget=budget,
        travel_style=travel_style,
        itinerary=json.dumps(itinerary),
        user_id=current_user.id
    )
    db.session.add(new_trip)
    db.session.commit()

    return render_template("result.html",
        itinerary=itinerary,
        destination=destination,
        days=days)

# ─── Create Database ───────────────────────────────────────

@app.route("/trip/<int:trip_id>")
@login_required
def view_trip(trip_id):
    trip = Trip.query.get_or_404(trip_id)
    itinerary = json.loads(trip.itinerary)
    return render_template("result.html",
        itinerary=itinerary,
        destination=trip.destination,
        days=trip.days)

with app.app_context():
    db.create_all()

if __name__ == "__main__":
    app.run(debug=True)