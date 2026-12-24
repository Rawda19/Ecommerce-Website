from flask import Blueprint, request, redirect, session, flash, render_template
from db import get_db_connection

cart_bp = Blueprint("cart", __name__)


@cart_bp.route("/cart")
def view_cart():
    if "user_id" not in session:
        return redirect("/login")

    user_id = session["user_id"]

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute(
        "SELECT cart_id FROM cart WHERE user_id = %s",
        (user_id,)
    )
    cart = cursor.fetchone()

    items = []
    if cart:
        cursor.execute("""
            SELECT
                ci.item_id,
                ci.quantity,
                ci.size,
                ci.color,
                p.product_id,
                p.name,
                p.price,
                p.image
            FROM cart_items ci
            JOIN products p
            ON ci.product_id = p.product_id
            WHERE ci.cart_id = %s
        """, (cart["cart_id"],))
        items = cursor.fetchall()

    total = 0
    for item in items:
        item["subtotal"] = item["price"] * item["quantity"]
        total += item["subtotal"]

    cursor.close()
    connection.close()

    return render_template(
        "cart.html",
        items=items,
        total=total
    )


@cart_bp.route("/cart/add/<int:product_id>", methods=["POST"])
def add_to_cart(product_id):
    if "user_id" not in session:
        return redirect("/login")

    user_id = session["user_id"]
    size = request.form.get("size", "").strip() or None
    color = request.form.get("color", "").strip() or None

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute(
        "SELECT product_id FROM products WHERE product_id = %s",
        (product_id,)
    )
    product = cursor.fetchone()

    if not product:
        cursor.close()
        connection.close()
        flash("Product not found")
        return redirect("/")

    cursor.execute(
        "SELECT cart_id FROM cart WHERE user_id = %s",
        (user_id,)
    )
    cart = cursor.fetchone()

    if not cart:
        cursor.execute(
            "INSERT INTO cart (user_id) VALUES (%s)",
            (user_id,)
        )
        cart_id = cursor.lastrowid
    else:
        cart_id = cart["cart_id"]

    cursor.execute("""
        INSERT INTO cart_items (cart_id, product_id, quantity, size, color)
        VALUES (%s, %s, 1, %s, %s)
        ON DUPLICATE KEY UPDATE quantity = quantity + 1
    """, (cart_id, product_id, size, color))

    connection.commit()
    cursor.close()
    connection.close()

    flash("Product added to cart")
    return redirect("/cart")


@cart_bp.route("/cart/update/<int:item_id>", methods=["POST"])
def update_quantity(item_id):
    if "user_id" not in session:
        return redirect("/login")

    quantity = request.form.get("quantity", type=int)

    if quantity is None or quantity < 1:
        flash("Invalid quantity")
        return redirect("/cart")

    user_id = session["user_id"]

    connection = get_db_connection()
    cursor = connection.cursor()

    cursor.execute("""
        UPDATE cart_items
        SET quantity = %s
        WHERE item_id = %s
        AND cart_id IN (
            SELECT cart_id
            FROM cart
            WHERE user_id = %s
        )
    """, (quantity, item_id, user_id))

    connection.commit()
    cursor.close()
    connection.close()

    return redirect("/cart")


@cart_bp.route("/cart/remove/<int:item_id>", methods=["POST"])
def remove_from_cart(item_id):
    if "user_id" not in session:
        return redirect("/login")

    user_id = session["user_id"]

    connection = get_db_connection()
    cursor = connection.cursor()

    cursor.execute("""
        DELETE FROM cart_items
        WHERE item_id = %s
        AND cart_id IN (
            SELECT cart_id
            FROM cart
            WHERE user_id = %s
        )
    """, (item_id, user_id))

    connection.commit()
    cursor.close()
    connection.close()

    flash("Product removed from cart")
    return redirect("/cart")