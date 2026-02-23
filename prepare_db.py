# prepare_db.py
import pandas as pd
import sqlite3
import os

def create_db():
    conn = sqlite3.connect('ecommerce.db')
    data_folder = "data"
    
    tables = {
        'customers': 'olist_customers_dataset.csv',
        'orders':    'olist_orders_dataset.csv',
        'payments':  'olist_order_payments_dataset.csv',
        'reviews':   'olist_order_reviews_dataset.csv',
        'items':     'olist_order_items_dataset.csv',
        # Tambahan untuk translasi kategori
        'product_categories': 'product_category_name_translation.csv',
        'products':  'olist_products_dataset.csv',
    }
    
    print("=" * 50)
    print("  LOADING OLIST → ecommerce.db")
    print("=" * 50)
    
    for table_name, csv_file in tables.items():
        full_path = os.path.join(data_folder, csv_file)
        if os.path.exists(full_path):
            df = pd.read_csv(full_path)
            # Normalisasi kolom datetime
            for col in df.columns:
                if "date" in col or "timestamp" in col:
                    df[col] = pd.to_datetime(df[col], errors="coerce").astype(str)
            df.to_sql(table_name, conn, if_exists='replace', index=False)
            print(f"  ✅ {table_name:<25} {len(df):>8,} rows")
        else:
            print(f"  ⚠️  SKIP: {full_path} tidak ditemukan")
    
    # ── Buat Views ────────────────────────────────────────
    print("\n  🔧 Membuat views...")
    
    conn.execute("DROP VIEW IF EXISTS monthly_satisfaction")
    conn.execute("""
        CREATE VIEW monthly_satisfaction AS
        SELECT 
            strftime('%Y-%m', review_creation_date) AS bulan,
            ROUND(AVG(review_score), 2)             AS rata_rata_score,
            COUNT(*)                                 AS total_review,
            SUM(CASE WHEN review_score >= 4 THEN 1 ELSE 0 END) AS review_positif,
            SUM(CASE WHEN review_score <= 2 THEN 1 ELSE 0 END) AS review_negatif
        FROM reviews
        GROUP BY strftime('%Y-%m', review_creation_date)
        ORDER BY bulan
    """)
    print("  ✅ view: monthly_satisfaction")
    
    conn.execute("DROP VIEW IF EXISTS complaint_detail")
    conn.execute("""
        CREATE VIEW complaint_detail AS
        SELECT
            r.review_score,
            r.review_comment_title   AS judul_keluhan,
            r.review_comment_message AS isi_keluhan,
            r.review_creation_date,
            o.order_status,
            c.customer_city          AS kota,
            c.customer_state         AS provinsi,
            COALESCE(pc.product_category_name_english, 
                     p.product_category_name) AS kategori_produk
        FROM reviews r
        JOIN orders   o  ON r.order_id   = o.order_id
        JOIN customers c  ON o.customer_id = c.customer_id
        LEFT JOIN items  i  ON o.order_id   = i.order_id
        LEFT JOIN products p ON i.product_id  = p.product_id
        LEFT JOIN product_categories pc 
                             ON p.product_category_name = pc.product_category_name
        WHERE r.review_score <= 2
    """)
    print("  ✅ view: complaint_detail")
    
    conn.execute("DROP VIEW IF EXISTS complaint_by_category")
    conn.execute("""
        CREATE VIEW complaint_by_category AS
        SELECT
            COALESCE(pc.product_category_name_english,
                     p.product_category_name,
                     'Uncategorized')       AS kategori,
            COUNT(*)                         AS jumlah_keluhan,
            ROUND(AVG(r.review_score), 2)   AS avg_score
        FROM reviews r
        JOIN orders   o  ON r.order_id   = o.order_id
        LEFT JOIN items  i  ON o.order_id   = i.order_id
        LEFT JOIN products p ON i.product_id  = p.product_id
        LEFT JOIN product_categories pc 
                             ON p.product_category_name = pc.product_category_name
        WHERE r.review_score <= 2
        GROUP BY kategori
        ORDER BY jumlah_keluhan DESC
    """)
    print("  ✅ view: complaint_by_category")
    
    conn.commit()
    conn.close()
    print(f"\n  🎉 ecommerce.db siap digunakan!\n")

if __name__ == "__main__":
    create_db()