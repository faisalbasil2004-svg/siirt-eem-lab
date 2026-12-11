import sqlite3
from pathlib import Path

DB_PATH = Path("lab_system.db")

def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS experiments (
            id INTEGER PRIMARY KEY,
            title TEXT NOT NULL,
            summary TEXT NOT NULL,
            pdf_file TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            title TEXT NOT NULL,
            content TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS missing_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            set_id INTEGER NOT NULL,
            component_name TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'Beklemede',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('active_experiment_id', '1')")
    cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('total_sets', '12')")

    experiments_data = [
        (1, "Deney 1: Ohm Kanunu ve Direnç Devreleri", "Gerilim, akım ve direnç arasındaki doğrusal ilişkinin incelenmesi.", "deney1.pdf"),
        (2, "Deney 2: Kirchhoff Akım ve Gerilim Kanunları (KCL & KVL)", "Seri ve paralel devrelerde düğüm ve çevre analizleri.", "deney2.pdf"),
        (3, "Deney 3: Thevenin ve Norton Eşdeğer Devreleri", "Karmaşık doğrusal devrelerin eşdeğer kaynak ve dirence indirgenmesi.", "deney3.pdf"),
        (4, "Deney 4: Maksimum Güç Transferi Teoremi", "Yük direncine aktarılan maksimum gücün deneysel olarak belirlenmesi.", "deney4.pdf"),
        (5, "Deney 5: RC ve RL Geçici Durum (Transient) Analizi", "Osiloskop ile kondansatör ve bobin şarj-deşarj eğrilerinin ölçülmesi.", "deney5.pdf"),
        (6, "Deney 6: AC Devrelerde Empedans ve Faz Farkı", "Sinüzoidal sinyallerde faz açısı ve empedans hesaplamaları.", "deney6.pdf"),
        (7, "Deney 7: Seri ve Paralel Rezonans Devreleri", "RLC devrelerinde rezonans frekansı ve bant genişliği ölçümü.", "deney7.pdf"),
    ]
    cursor.executemany(
        "INSERT OR IGNORE INTO experiments (id, title, summary, pdf_file) VALUES (?, ?, ?, ?)",
        experiments_data
    )

    cursor.execute("SELECT COUNT(*) FROM documents")
    if cursor.fetchone()[0] == 0:
        docs_data = [
            ("Kurallar", "Laboratuvar Güvenlik Kuralları",
             "1. Devre bağlantıları tamamlanmadan güç kaynağını açmayınız.\n"
             "2. Ölçüm aletlerinin kademesini ölçüm yapmadan önce kontrol ediniz.\n"
             "3. Deney bitiminde tüm cihazları kapatıp kabloları düzenli bırakınız."),
            ("Cihaz", "Dijital Osiloskop Kullanım Talimatı",
             "AC/DC Coupling: Sadece alternatif bileşeni görmek için AC, DC ofset dahil tüm sinyali görmek için DC seçilir. "
             "Otomatik ölçekleme için AUTOSET tuşunu kullanınız."),
            ("Cihaz", "Sinyal Jeneratörü Kullanım Talimatı",
             "Frekans ayarı için FREQ tuşuna basıp sayısal tuş takımından değeri giriniz. "
             "Genlik ayarı için AMPL tuşunu kullanınız ve çıkışın aktif (OUTPUT ON) olduğundan emin olunuz."),
            ("Cihaz", "Dijital Multimetre Kullanım Talimatı",
             "Direnç ölçümü (Ω) mutlaka devre enerjisizken yapılır. "
             "Akım ölçümünde problar devreye seri, gerilim ölçümünde paralel bağlanır.")
        ]
        cursor.executemany(
            "INSERT INTO documents (category, title, content) VALUES (?, ?, ?)",
            docs_data
        )

    conn.commit()
    conn.close()
    print("Veritabani basariyla olusturuldu: lab_system.db")

if __name__ == "__main__":
    init_db()
