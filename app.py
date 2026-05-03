# -*- coding: utf-8 -*-
"""校园二手交易平台 — Flask + SQLite，满足数据库大作业功能要求。"""
import sqlite3
import datetime
from flask import Flask, render_template, request, redirect, url_for, g, flash

app = Flask(__name__)
app.secret_key = 'campus_shop_secret_key'
DATABASE = 'campus.db'


def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys = ON')
    return db


@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()


def _next_order_id(db):
    row = db.execute(
        "SELECT order_id FROM Orders WHERE order_id LIKE 'o%' ORDER BY order_id DESC LIMIT 1"
    ).fetchone()
    if not row:
        return 'o001'
    n = int(row[0][1:]) + 1
    return 'o%03d' % n


def init_db():
    with app.app_context():
        db = get_db()
        db.executescript("""
            CREATE TABLE IF NOT EXISTS User (
                user_id TEXT PRIMARY KEY,
                user_name TEXT NOT NULL,
                phone TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS Item (
                item_id TEXT PRIMARY KEY,
                item_name TEXT NOT NULL,
                category TEXT NOT NULL,
                price REAL NOT NULL CHECK (price >= 0),
                status INTEGER NOT NULL DEFAULT 0 CHECK (status IN (0, 1)),
                seller_id TEXT NOT NULL,
                FOREIGN KEY (seller_id) REFERENCES User(user_id)
            );
            CREATE TABLE IF NOT EXISTS Orders (
                order_id TEXT PRIMARY KEY,
                item_id TEXT NOT NULL UNIQUE,
                buyer_id TEXT NOT NULL,
                order_date TEXT NOT NULL,
                FOREIGN KEY (item_id) REFERENCES Item(item_id),
                FOREIGN KEY (buyer_id) REFERENCES User(user_id)
            );
            DROP VIEW IF EXISTS sold_items_view;
            DROP VIEW IF EXISTS unsold_items_view;
            CREATE VIEW sold_items_view AS
            SELECT i.item_name AS item_name, o.buyer_id AS buyer_id
            FROM Item i
            INNER JOIN Orders o ON o.item_id = i.item_id
            WHERE i.status = 1;
            CREATE VIEW unsold_items_view AS
            SELECT item_id, item_name, category, price, seller_id
            FROM Item
            WHERE status = 0;
        """)
        db.commit()

        cursor = db.execute('SELECT COUNT(*) AS c FROM User')
        if cursor.fetchone()['c'] == 0:
            db.executescript("""
                INSERT INTO User VALUES ('u001', 'ZhangSan', '13800000001');
                INSERT INTO User VALUES ('u002', 'LiSi', '13800000002');
                INSERT INTO User VALUES ('u003', 'WangWu', '13800000003');
                INSERT INTO User VALUES ('u004', 'ZhaoLiu', '13800000004');

                INSERT INTO Item VALUES
                    ('i001', 'CalculusBook', 'Book', 20.0, 0, 'u001'),
                    ('i002', 'DeskLamp', 'DailyGoods', 35.0, 1, 'u002'),
                    ('i003', 'Microcontroller', 'Electronics', 850.0, 0, 'u001'),
                    ('i004', 'Chair', 'Furniture', 50.0, 1, 'u003'),
                    ('i005', 'WaterBottle', 'DailyGoods', 15.0, 0, 'u004');

                INSERT INTO Orders VALUES ('o001', 'i002', 'u001', '2026-05-01');
                INSERT INTO Orders VALUES ('o002', 'i004', 'u002', '2026-05-01');
            """)
            db.execute("UPDATE Item SET status = 1 WHERE item_id = 'i002'")
            db.commit()


def _parse_float(name, args):
    s = args.get(name, '').strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _item_filters(args, prefix='i'):
    """Build WHERE fragments for Item columns (alias prefix)."""
    conds = []
    params = []
    st = args.get('status', '').strip()
    if st in ('0', '1'):
        conds.append('%s.status = ?' % prefix)
        params.append(int(st))
    cat = args.get('category', '').strip()
    if cat:
        conds.append('%s.category = ?' % prefix)
        params.append(cat)
    sid = args.get('seller_id', '').strip()
    if sid:
        conds.append('%s.seller_id = ?' % prefix)
        params.append(sid)
    pmin = _parse_float('price_min', args)
    if pmin is not None:
        conds.append('%s.price >= ?' % prefix)
        params.append(pmin)
    pmax = _parse_float('price_max', args)
    if pmax is not None:
        conds.append('%s.price <= ?' % prefix)
        params.append(pmax)
    pgt = _parse_float('price_gt', args)
    if pgt is not None:
        conds.append('%s.price > ?' % prefix)
        params.append(pgt)
    return conds, params


def nav_links():
    return [
        ('/', '首页'),
        ('/items', '商品列表'),
        ('/users', '用户列表'),
        ('/orders', '订单列表'),
        ('/ops', '数据操作'),
        ('/queries', '查询'),
        ('/stats', '统计'),
        ('/views_page', '视图'),
    ]


@app.route('/')
def index():
    return render_template('home.html', nav=nav_links())


@app.route('/items')
def items():
    db = get_db()
    rows = db.execute('SELECT * FROM Item ORDER BY status ASC, item_id').fetchall()
    buyers = db.execute(
        'SELECT user_id, user_name FROM User ORDER BY user_id'
    ).fetchall()
    return render_template(
        'items.html', nav=nav_links(), items=rows, buyers=buyers
    )


@app.route('/users')
def users():
    db = get_db()
    rows = db.execute('SELECT * FROM User ORDER BY user_id').fetchall()
    return render_template('users.html', nav=nav_links(), users=rows)


@app.route('/orders')
def orders():
    db = get_db()
    sql = """
        SELECT o.order_id, i.item_name, u.user_name AS buyer_name, o.order_date
        FROM Orders o
        JOIN Item i ON o.item_id = i.item_id
        JOIN User u ON o.buyer_id = u.user_id
        ORDER BY o.order_id
    """
    rows = db.execute(sql).fetchall()
    return render_template('orders.html', nav=nav_links(), orders=rows)


@app.route('/buy/<item_id>', methods=['POST'])
def buy(item_id):
    db = get_db()
    buyer_id = request.form.get('buyer_id') or 'u003'
    today = datetime.datetime.now().strftime('%Y-%m-%d')
    try:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute(
            'SELECT item_id, item_name, status FROM Item WHERE item_id = ?', (item_id,)
        ).fetchone()
        if not row:
            db.rollback()
            flash('商品不存在', 'error')
            return redirect(url_for('items'))
        if row['status'] != 0:
            db.rollback()
            flash('已售商品不能再次购买', 'error')
            return redirect(url_for('items'))
        oid = _next_order_id(db)
        db.execute(
            """INSERT INTO Orders (order_id, item_id, buyer_id, order_date)
               VALUES (?, ?, ?, ?)""",
            (oid, item_id, buyer_id, today),
        )
        cur = db.execute(
            'UPDATE Item SET status = 1 WHERE item_id = ? AND status = 0', (item_id,)
        )
        if cur.rowcount != 1:
            db.rollback()
            flash('购买失败（商品状态已变化）', 'error')
            return redirect(url_for('items'))
        db.commit()
        flash('购买成功：%s' % row['item_name'], 'success')
    except sqlite3.IntegrityError:
        db.rollback()
        flash('购买失败：该商品已有订单或数据冲突', 'error')
    except Exception:
        db.rollback()
        flash('购买失败', 'error')
    return redirect(url_for('items'))


@app.route('/ops', methods=['GET', 'POST'])
def ops():
    db = get_db()
    if request.method == 'POST':
        act = request.form.get('action')
        try:
            if act == 'add':
                iid = request.form.get('item_id', '').strip()
                name = request.form.get('item_name', '').strip()
                cat = request.form.get('category', '').strip()
                price = float(request.form.get('price', 0))
                sid = request.form.get('seller_id', '').strip()
                if not all([iid, name, cat, sid]):
                    flash('新增商品：请填写完整字段', 'error')
                else:
                    db.execute(
                        """INSERT INTO Item (item_id, item_name, category, price, status, seller_id)
                           VALUES (?, ?, ?, ?, 0, ?)""",
                        (iid, name, cat, price, sid),
                    )
                    db.commit()
                    flash('已插入新商品', 'success')
            elif act == 'price':
                iid = request.form.get('item_id', '').strip()
                price = float(request.form.get('price', 0))
                db.execute('UPDATE Item SET price = ? WHERE item_id = ?', (price, iid))
                db.commit()
                flash('已修改价格', 'success')
            elif act == 'delete':
                iid = request.form.get('item_id', '').strip()
                row = db.execute(
                    'SELECT status FROM Item WHERE item_id = ?', (iid,)
                ).fetchone()
                if not row:
                    flash('商品不存在', 'error')
                elif row['status'] != 0:
                    flash('只能删除未售出商品', 'error')
                else:
                    db.execute('DELETE FROM Item WHERE item_id = ? AND status = 0', (iid,))
                    db.commit()
                    flash('已删除未售出商品', 'success')
        except Exception as e:
            db.rollback()
            flash('操作失败：%s' % e, 'error')
        return redirect(url_for('ops'))

    users_rows = db.execute('SELECT user_id, user_name FROM User ORDER BY user_id').fetchall()
    items_rows = db.execute('SELECT item_id, item_name, status FROM Item ORDER BY item_id').fetchall()
    return render_template(
        'ops.html',
        nav=nav_links(),
        users_list=users_rows,
        items_list=items_rows,
    )


@app.route('/queries', methods=['GET'])
def queries():
    db = get_db()
    args = request.args
    run = args.get('run', '').strip()
    rows = []
    columns = []
    error = ''
    summary = ''

    if run == '1':
        mode = args.get('display', 'items').strip()
        ic, ip = _item_filters(args, 'i')

        if mode == 'seller_bought':
            sid = args.get('seller_id', '').strip()
            if not sid:
                error = '「卖家维度：是否已售出」须填写卖家ID。'
            else:
                wh = ['i.seller_id = ?']
                pr = [sid]
                for c, p in zip(ic, ip):
                    if 'i.seller_id' not in c:
                        wh.append(c)
                        pr.extend(p)
                where_sql = ' AND '.join(wh) if wh else '1'
                summary = '卖家 %s 的商品及是否已产生订单' % sid
                sql = """
                    SELECT i.item_id, i.item_name, i.category, i.price, i.status,
                           CASE WHEN o.order_id IS NOT NULL THEN '是' ELSE '否' END AS purchased
                    FROM Item i
                    LEFT JOIN Orders o ON o.item_id = i.item_id
                    WHERE """ + where_sql + """
                    ORDER BY i.item_id
                """
                rows = db.execute(sql, pr).fetchall()
                columns = [
                    ('item_id', '商品ID'),
                    ('item_name', '名称'),
                    ('category', '分类'),
                    ('price', '价格'),
                    ('status', '状态'),
                    ('purchased', '是否已购买'),
                ]

        elif mode == 'sold_buyer':
            wh = ['i.status = 1']
            pr = []
            for c, p in zip(ic, ip):
                if 'i.status' not in c:
                    wh.append(c)
                    pr.extend(p)
            where_sql = ' AND '.join(wh)
            summary = '已售商品及买家姓名（已固定仅含已售出）'
            sql = """
                SELECT i.item_id, i.item_name, i.category, i.price, i.seller_id,
                       u.user_id AS buyer_id, u.user_name AS buyer_name
                FROM Item i
                JOIN Orders o ON o.item_id = i.item_id
                JOIN User u ON o.buyer_id = u.user_id
                WHERE """ + where_sql + """
                ORDER BY i.item_id
            """
            rows = db.execute(sql, pr).fetchall()
            columns = [
                ('item_id', '商品ID'),
                ('item_name', '名称'),
                ('category', '分类'),
                ('price', '价格'),
                ('seller_id', '卖家'),
                ('buyer_id', '买家ID'),
                ('buyer_name', '买家姓名'),
            ]

        elif mode == 'orders':
            wh_o = []
            pr_o = []
            buyer = args.get('buyer_id', '').strip()
            if buyer:
                wh_o.append('o.buyer_id = ?')
                pr_o.append(buyer)
            ic2, ip2 = _item_filters(args, 'i')
            for c, p in zip(ic2, ip2):
                wh_o.append(c)
                pr_o.extend(p)
            where_sql = ' AND '.join(wh_o) if wh_o else '1'
            summary = '订单明细（商品名、买家、日期），可按买家与商品条件筛选'
            sql = """
                SELECT o.order_id, i.item_name, u.user_name AS buyer_name, o.order_date,
                       i.category, i.price, i.seller_id
                FROM Orders o
                JOIN Item i ON o.item_id = i.item_id
                JOIN User u ON o.buyer_id = u.user_id
                WHERE """ + where_sql + """
                ORDER BY o.order_id
            """
            rows = db.execute(sql, pr_o).fetchall()
            columns = [
                ('order_id', '订单ID'),
                ('item_name', '商品名'),
                ('buyer_name', '买家名'),
                ('order_date', '日期'),
                ('category', '商品分类'),
                ('price', '商品价格'),
                ('seller_id', '卖家'),
            ]

        else:
            # items — Item 表，筛选条件作用于商品字段
            if not ic:
                summary = '全部商品（无筛选条件）'
                sql = (
                    'SELECT item_id, item_name, category, price, status, seller_id '
                    'FROM Item ORDER BY item_id'
                )
                rows = db.execute(sql).fetchall()
            else:
                summary = '商品列表（按条件筛选）'
                where_sql = ' AND '.join(ic)
                sql = (
                    'SELECT item_id, item_name, category, price, status, seller_id '
                    'FROM Item i WHERE ' + where_sql + ' ORDER BY item_id'
                )
                rows = db.execute(sql, ip).fetchall()
            columns = [
                ('item_id', '商品ID'),
                ('item_name', '名称'),
                ('category', '分类'),
                ('price', '价格'),
                ('status', '状态'),
                ('seller_id', '卖家'),
            ]

    users_rows = db.execute(
        'SELECT user_id, user_name FROM User ORDER BY user_id'
    ).fetchall()
    return render_template(
        'queries.html',
        nav=nav_links(),
        rows=rows,
        columns=columns,
        error=error,
        summary=summary,
        args=args,
        ran=run == '1',
        users=users_rows,
    )


@app.route('/stats')
def stats():
    db = get_db()
    total = db.execute('SELECT COUNT(*) AS n FROM Item').fetchone()['n']
    by_cat = db.execute(
        'SELECT category, COUNT(*) AS cnt FROM Item GROUP BY category ORDER BY category'
    ).fetchall()
    avg_price = db.execute('SELECT AVG(price) AS a FROM Item').fetchone()['a']
    top_seller = db.execute(
        """
        SELECT seller_id, COUNT(*) AS cnt
        FROM Item
        GROUP BY seller_id
        ORDER BY cnt DESC
        LIMIT 1
        """
    ).fetchone()
    return render_template(
        'stats.html',
        nav=nav_links(),
        total=total,
        by_cat=by_cat,
        avg_price=avg_price,
        top_seller=top_seller,
    )


@app.route('/views_page')
def views_page():
    db = get_db()
    sold_v = db.execute('SELECT * FROM sold_items_view').fetchall()
    unsold_v = db.execute('SELECT * FROM unsold_items_view').fetchall()
    return render_template(
        'views_page.html',
        nav=nav_links(),
        sold_v=sold_v,
        unsold_v=unsold_v,
    )


if __name__ == '__main__':
    init_db()
    app.run(debug=True)
