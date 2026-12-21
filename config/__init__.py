# Sur macOS uniquement : PyMySQL (pur Python) se fait passer pour mysqlclient (MySQLdb),
# ce qui évite de compiler mysqlclient. Sur Linux (VPS), on utilise le vrai mysqlclient.
import platform

if platform.system() == 'Darwin':
    import pymysql

    pymysql.install_as_MySQLdb()
