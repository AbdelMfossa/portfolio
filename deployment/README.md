# Guide de déploiement (VPS Ubuntu)

Ce dossier contient les fichiers de configuration nécessaires pour que ton application Django tourne en permanence (Gunicorn via Systemd) et réponde sur le web (via Nginx).

**Hypothèses** :
- Le nom d'utilisateur Ubuntu est `ubuntu` (adapter dans `gunicorn_portfolio.service` si c'est `root` ou autre).
- Le projet sera cloné dans `/var/www/portfolio`.

## 1. Copie des fichiers Systemd (pour Gunicorn)
Exécute ces commandes depuis le dossier racine du projet sur ton serveur :

```bash
sudo cp deployment/gunicorn_portfolio.socket /etc/systemd/system/
sudo cp deployment/gunicorn_portfolio.service /etc/systemd/system/
```

Activer et démarrer Gunicorn :
```bash
sudo systemctl start gunicorn_portfolio.socket
sudo systemctl enable gunicorn_portfolio.socket
sudo systemctl status gunicorn_portfolio.socket
```
*(Si ça dit active/running, c'est parfait !)*

## 2. Configuration de Nginx
Toujours depuis ton serveur :

```bash
# Copie ta configuration nginx
sudo cp deployment/abdelmfossa.com /etc/nginx/sites-available/

# Crée le lien symbolique pour l'activer
sudo ln -s /etc/nginx/sites-available/abdelmfossa.com /etc/nginx/sites-enabled/

# Vérifie que tu n'as pas de conflit nginx (Syntax OK)
sudo nginx -t

# Redémarre Nginx
sudo systemctl restart nginx
```

## 3. Configuration HTTPS (Certbot)
Une fois ton nom de domaine lié à l'IP de ton serveur, lance Let's Encrypt :

```bash
sudo apt install python3-certbot-nginx
sudo certbot --nginx -d abdelmfossa.com -d www.abdelmfossa.com
```

Cerbot va automatiquement trouver ton bloc server dans le fichier /etc/nginx/sites-available/abdelmfossa.com et ajouter le HTTPS sécurisé !


---

## 4. Migration SQLite → MySQL

Cette procédure bascule le site de `db.sqlite3` vers MySQL **sans perte de données** (contenu, utilisateur admin, liens courts, messages, visites). Prévoir ~15 min ; le site reste en ligne sur SQLite jusqu'au redémarrage final.

> Les sessions ne sont pas migrées : tu devras simplement te reconnecter à l'admin.

### 4.1 Sauvegarde

```bash
cd /var/www/portfolio
cp db.sqlite3 ~/db.sqlite3.backup-$(date +%Y%m%d-%H%M)
cp .env ~/.env.backup-$(date +%Y%m%d-%H%M)
```

### 4.2 Installer MySQL 8 et les dépendances de `mysqlclient`

```bash
sudo apt update
sudo apt install mysql-server python3-dev default-libmysqlclient-dev build-essential pkg-config
sudo systemctl enable --now mysql
sudo mysql_secure_installation   # recommandé
```

> Django 5.2 exige **MySQL 8.0.11+** (ou MariaDB 10.5+). Vérifie avec `mysql --version`.

### 4.3 Créer la base et l'utilisateur

Génère un mot de passe (`openssl rand -base64 24`), puis :

```bash
sudo mysql
```
```sql
CREATE DATABASE portfolio CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'portfolio'@'localhost' IDENTIFIED BY 'MOT_DE_PASSE_GENERE';
CREATE USER 'portfolio'@'127.0.0.1' IDENTIFIED BY 'MOT_DE_PASSE_GENERE';
GRANT ALL PRIVILEGES ON portfolio.* TO 'portfolio'@'localhost';
GRANT ALL PRIVILEGES ON portfolio.* TO 'portfolio'@'127.0.0.1';
FLUSH PRIVILEGES;
EXIT;
```

### 4.4 Mettre à jour le code et les dépendances

```bash
cd /var/www/portfolio
git pull
source venv/bin/activate
pip install -r requirements.txt   # installe mysqlclient (Linux) ; PyMySQL n'est utilisé que sur macOS
```

### 4.5 Configurer le `.env`

Ajoute / modifie dans `/var/www/portfolio/.env` :

```env
DEBUG=False

DB_ENGINE=mysql
DB_NAME=portfolio
DB_USER=portfolio
DB_PASSWORD=MOT_DE_PASSE_GENERE
DB_HOST=127.0.0.1
DB_PORT=3306

# reCAPTCHA v2 Invisible (https://www.google.com/recaptcha/admin)
RECAPTCHA_SITE_KEY=...
RECAPTCHA_SECRET_KEY=...
```

> ⚠️ Dès que ce `.env` est enregistré, toute commande `manage.py` vise MySQL. Gunicorn, lui, continue sur SQLite tant qu'il n'est pas redémarré.

### 4.6 Créer les tables et importer les données

```bash
python manage.py check --database default      # teste la connexion MySQL
python manage.py migrate
python manage.py merge_sqlite --vps db.sqlite3
```

La commande affiche le nombre d'objets importés par modèle. Elle s'exécute en **une seule transaction** (tout ou rien) et refuse de tourner sur une base non vide. Les valeurs refusées par MySQL (IP invalides injectées par des bots, textes trop longs) sont corrigées et signalées par `Corrigé : ...`.

> Pour importer aussi des données d'une autre base (ex. ta base locale) : `--local autre.sqlite3` (seuls les messages de contact et les visites sont ajoutés, avec de nouveaux ID).

### 4.7 Basculer le site

```bash
python manage.py compilemessages --ignore=venv
python manage.py collectstatic --noinput
sudo systemctl restart gunicorn_portfolio
sudo systemctl status gunicorn_portfolio --no-pager
```

Vérifie le site, l'admin (reconnexion), un lien court et le formulaire de contact (badge reCAPTCHA visible en bas à droite).

### 4.8 Retour arrière (si besoin)

Remets `DB_ENGINE=sqlite` dans le `.env` (ou restaure `~/.env.backup-*`) puis `sudo systemctl restart gunicorn_portfolio`. Le fichier `db.sqlite3` n'a pas été modifié par la migration.

### 4.9 Après quelques jours

- Archive puis supprime `db.sqlite3` du dossier du projet.
- Sauvegarde régulière de MySQL, par ex. via cron :
  ```bash
  mysqldump --single-transaction -u portfolio -p portfolio | gzip > ~/backups/portfolio-$(date +%F).sql.gz
  ```

---

## 5. Nettoyage des messages de spam

Les messages envoyés par des bots avant l'ajout de reCAPTCHA peuvent être détectés automatiquement (liens telegra.ph, arnaques, domaines jetables, envois de masse, charabia...) :

```bash
python manage.py clean_contact_spam            # simulation : affiche le bilan et les messages conservés
python manage.py clean_contact_spam --delete   # suppression effective des messages détectés
```

Les messages conservés (prospection commerciale, vrais contacts) sont listés pour être triés manuellement dans l'admin.

## 6. IP des visiteurs

Django lit l'IP réelle dans l'en-tête `X-Real-IP`, défini par Nginx via `include proxy_params` (voir `abdelmfossa.com`). `X-Forwarded-For` est volontairement ignoré car falsifiable par le client. Si tu modifies la config Nginx, garde `include proxy_params;` dans le bloc `location /`.


---

## 7. Notifications de contact (Telegram + Gmail SMTP)

À chaque message valide (après reCAPTCHA), le serveur envoie en arrière-plan une notification Telegram et un email avec `Reply-To` sur l'adresse du visiteur (`portfolio/notifications.py`). Chaque canal s'active automatiquement dès que ses variables `.env` sont remplies :

```env
# Email SMTP Gmail (mot de passe d'application, PAS le mot de passe du compte)
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=ton-email@gmail.com
EMAIL_HOST_PASSWORD=xxxx xxxx xxxx xxxx
CONTACT_NOTIFICATION_EMAIL=ton-email@gmail.com

# Bot Telegram
TELEGRAM_BOT_TOKEN=123456789:AA...
TELEGRAM_CHAT_ID=123456789
```

### Obtenir les identifiants
- **Gmail / Google Workspace** : active la validation en 2 étapes sur ton compte Google, puis va dans *Compte Google → Sécurité → Mots de passe des applications* pour générer un mot de passe dédié « Portfolio ».
- **Telegram** :
  1. Envoie `/newbot` à `@BotFather` pour obtenir `TELEGRAM_BOT_TOKEN`.
  2. Démarre une conversation avec ton nouveau bot (clique sur *Démarrer*), puis récupère ton `TELEGRAM_CHAT_ID` via `@userinfobot` (ou en ouvrant `https://api.telegram.org/bot<TOKEN>/getUpdates`).

Après modification du `.env`, redémarre Gunicorn (`sudo systemctl restart gunicorn_portfolio`).
