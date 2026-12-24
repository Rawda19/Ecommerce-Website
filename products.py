import os
from decimal import Decimal, InvalidOperation
from flask import Blueprint, request, redirect, url_for, session, flash, render_template
from db import get_db_connection

products_bp = Blueprint("products", __name__)

ALLOWED_STATUSES = ("Delivering", "Delivered", "Cancelled")
ALLOWED_GENDERS = ("Men", "Women", "Kids")


def _admin_email() -> str:
    return os.getenv("ADMIN_EMAIL", "").strip().lower()


def _instapay_number() -> str:
    return os.getenv("INSTAPAY_NUMBER", "").strip()


def is_admin() -> bool:
    email = session.get("user_email", "")
    admin = _admin_email()
    return bool(admin) and isinstance(email, str) and email.strip().lower() == admin


@products_bp.route("/store")
def store():
    if "user_id" not in session:
        return redirect("/login")

    selected_category = request.args.get("category_id", type=int)
    selected_gender = request.args.get("gender", "").strip()

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("SELECT category_id, name FROM categories ORDER BY name ASC")
    categories = cursor.fetchall()

    query = """
        SELECT
            p.product_id,
            p.name,
            p.description,
            p.price,
            p.image,
            p.material,
            p.gender,
            p.category_id,
            c.name AS category_name
        FROM products p
        LEFT JOIN categories c ON p.category_id = c.category_id
        WHERE 1=1
    """
    params = []

    if selected_category:
        query += " AND p.category_id = %s"
        params.append(selected_category)

    if selected_gender in ALLOWED_GENDERS:
        query += " AND p.gender = %s"
        params.append(selected_gender)

    query += " ORDER BY p.product_id DESC"

    cursor.execute(query, tuple(params))
    products = cursor.fetchall()

    for product in products:
        cursor.execute("""
            SELECT variant_id, size, color, stock_quantity
            FROM product_variants
            WHERE product_id = %s
            ORDER BY size, color
        """, (product["product_id"],))
        product["variants"] = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template(
        "store.html",
        products=products,
        categories=categories,
        genders=ALLOWED_GENDERS,
        selected_category=selected_category,
        selected_gender=selected_gender,
        is_admin=is_admin()
    )


@products_bp.route("/store/add", methods=["POST"])
def add_product():
    if "user_id" not in session:
        return redirect("/login")

    if not is_admin():
        flash("Only the store admin can add items.")
        return redirect(url_for("products.store"))

    name = request.form.get("name", "").strip()
    description = request.form.get("description", "").strip()
    image = request.form.get("image", "").strip()
    price_raw = request.form.get("price", "").strip()
    category_id = request.form.get("category_id", type=int)
    material = request.form.get("material", "Cotton").strip() or "Cotton"
    gender = request.form.get("gender", "Men").strip()

    if gender not in ALLOWED_GENDERS:
        gender = "Men"

    size = request.form.get("size", "").strip()
    color = request.form.get("color", "").strip()
    stock_quantity = request.form.get("stock_quantity", default=0, type=int)

    if not name or not description or not image or not price_raw:
        flash("Please provide picture URL/path, name, description, and price.")
        return redirect(url_for("products.store"))

    try:
        price = Decimal(price_raw)
        if price < 0:
            raise InvalidOperation()
    except InvalidOperation:
        flash("Invalid price.")
        return redirect(url_for("products.store"))

    connection = get_db_connection()
    cursor = connection.cursor()

    cursor.execute("""
        INSERT INTO products (name, description, price, image, category_id, material, gender)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
    """, (name, description, price, image, category_id, material, gender))
    product_id = cursor.lastrowid

    if size and color:
        cursor.execute("""
            INSERT INTO product_variants (product_id, size, color, stock_quantity)
            VALUES (%s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE stock_quantity = VALUES(stock_quantity)
        """, (product_id, size, color, max(0, stock_quantity)))

    connection.commit()
    cursor.close()
    connection.close()

    flash("Item added to store.")
    return redirect(url_for("products.store"))


@products_bp.route("/store/delete/<int:product_id>", methods=["POST"])
def delete_product(product_id):
    if "user_id" not in session:
        return redirect("/login")

    if not is_admin():
        flash("Only the store admin can remove items.")
        return redirect(url_for("products.store"))

    connection = get_db_connection()
    cursor = connection.cursor()

    cursor.execute("DELETE FROM products WHERE product_id = %s", (product_id,))
    connection.commit()

    cursor.close()
    connection.close()

    flash("Item removed from store.")
    return redirect(url_for("products.store"))


@products_bp.route("/checkout", methods=["GET", "POST"])
def checkout():
    if "user_id" not in session:
        return redirect("/login")

    user_id = session["user_id"]
    instapay_number = _instapay_number()

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("SELECT cart_id FROM cart WHERE user_id = %s", (user_id,))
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
            JOIN products p ON ci.product_id = p.product_id
            WHERE ci.cart_id = %s
        """, (cart["cart_id"],))
        items = cursor.fetchall()

    total = Decimal("0.00")
    for item in items:
        item_price = Decimal(str(item["price"]))
        subtotal = item_price * item["quantity"]
        item["subtotal"] = subtotal
        total += subtotal

    if not items:
        cursor.close()
        connection.close()
        flash("Your cart is empty.")
        return redirect("/cart")

    if request.method == "POST":
        refund_phone = request.form.get("refund_phone", "").strip()

        if not refund_phone:
            cursor.close()
            connection.close()
            flash("A phone number for refunds is required to place an order.")
            return redirect(url_for("products.checkout"))

        if not instapay_number:
            cursor.close()
            connection.close()
            flash("InstaPay payment number is not configured.")
            return redirect(url_for("products.checkout"))

        cursor.execute("""
            INSERT INTO orders (user_id, refund_phone, instapay_target, total_amount, status)
            VALUES (%s, %s, %s, %s, 'Delivering')
        """, (user_id, refund_phone, instapay_number, total))
        order_id = cursor.lastrowid

        for item in items:
            cursor.execute("""
                INSERT INTO order_items (order_id, product_id, product_name, unit_price, quantity, size, color)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (
                order_id,
                item["product_id"],
                item["name"],
                Decimal(str(item["price"])),
                item["quantity"],
                item.get("size"),
                item.get("color")
            ))

            if item.get("size") and item.get("color"):
                cursor.execute("""
                    UPDATE product_variants
                    SET stock_quantity = GREATEST(stock_quantity - %s, 0)
                    WHERE product_id = %s AND size = %s AND color = %s
                """, (item["quantity"], item["product_id"], item["size"], item["color"]))

        cursor.execute("DELETE FROM cart_items WHERE cart_id = %s", (cart["cart_id"],))
        connection.commit()

        cursor.close()
        connection.close()

        flash("Order placed! Complete your InstaPay transfer and track it on Orders.")
        return redirect(url_for("products.orders"))

    cursor.close()
    connection.close()

    return render_template(
        "checkout.html",
        items=items,
        total=total,
        instapay_number=instapay_number
    )


@products_bp.route("/orders")
def orders():
    if "user_id" not in session:
        return redirect("/login")

    user_id = session["user_id"]
    admin = is_admin()

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    if admin:
        cursor.execute("""
            SELECT
                o.order_id,
                o.user_id,
                u.email AS buyer_email,
                o.refund_phone,
                o.instapay_target,
                o.total_amount,
                o.status,
                o.created_at
            FROM orders o
            JOIN users u ON o.user_id = u.user_id
            ORDER BY o.order_id DESC
        """)
    else:
        cursor.execute("""
            SELECT
                o.order_id,
                o.user_id,
                o.refund_phone,
                o.instapay_target,
                o.total_amount,
                o.status,
                o.created_at
            FROM orders o
            WHERE o.user_id = %s
            ORDER BY o.order_id DESC
        """, (user_id,))

    orders_list = cursor.fetchall()

    for order in orders_list:
        cursor.execute("""
            SELECT product_name, unit_price, quantity, size, color
            FROM order_items
            WHERE order_id = %s
        """, (order["order_id"],))
        order["items"] = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template(
        "orders.html",
        orders=orders_list,
        is_admin=admin,
        statuses=ALLOWED_STATUSES
    )


@products_bp.route("/orders/<int:order_id>/status", methods=["POST"])
def update_order_status(order_id):
    if "user_id" not in session:
        return redirect("/login")

    if not is_admin():
        flash("Only the store admin can change order status.")
        return redirect(url_for("products.orders"))

    new_status = request.form.get("status", "").strip()
    if new_status not in ALLOWED_STATUSES:
        flash("Invalid order status.")
        return redirect(url_for("products.orders"))

    connection = get_db_connection()
    cursor = connection.cursor()

    cursor.execute("""
        UPDATE orders
        SET status = %s
        WHERE order_id = %s
    """, (new_status, order_id))

    connection.commit()
    cursor.close()
    connection.close()

    flash("Order status updated.")
    return redirect(url_for("products.orders"))