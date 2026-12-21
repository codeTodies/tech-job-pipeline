import psycopg2

from src import config


def get_connection():
    try:
        conn = psycopg2.connect(database=config.DB,
                            user=config.USER,
                            password=config.PASSWORD,
                            host=config.HOST,
                            port=config.PORT)
        return conn
    except psycopg2.Error as e:
        print(f"Database connection failed: {e}")
        raise

if __name__ == "__main__":
    conn = None
    try:
        conn = get_connection()
        with conn.cursor() as cur:
            cur.execute("""SELECT current_database()""")
            result = cur.fetchone()
            print(result)
    finally:
        if conn is not None:
            conn.close()