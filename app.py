from flask import Flask, render_template
from dotenv import load_dotenv
from auth import auth_bp
from cart import cart_bp
from products import products_bp
import os

load_dotenv()

app = Flask(__name__)

app.secret_key = os.getenv("SECRET_KEY") or "dev-fallback-secret-change-in-prod"

app.register_blueprint(auth_bp)
app.register_blueprint(cart_bp)
app.register_blueprint(products_bp)


@app.route("/")
def home():
    return render_template("login.html")


if __name__ == "__main__":
    debug_mode = os.getenv("FLASK_DEBUG", "False").lower() == "true"
    app.run(debug=debug_mode)