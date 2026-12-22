# Redirection 301 www -> apex (évite le contenu dupliqué dans Google)
server {
    listen 80;
    server_name www.abdelmfossa.com;
    return 301 https://abdelmfossa.com$request_uri;
}

server {
    listen 80;
    server_name abdelmfossa.com;
    client_max_body_size 20M;

    # /favicon.ico est servi par Django/WhiteNoise (redirection 301 vers le fichier statique hashé)
    
    # Nginx sert les fichiers médias ajoutés par l'utilisateur plus tard.
    # Whitenoise s'occupe déjà silencieusement des fichiers statiques.
    location /media/ {
        root /var/www/portfolio;
    }

    # Transfère tout le reste du trafic web à notre application Django via Gunicorn
    location / {
        # proxy_params définit "X-Real-IP $remote_addr" : IP réelle du visiteur,
        # toujours écrasée par Nginx (non falsifiable), lue par portfolio/utils.py.
        include proxy_params;
        proxy_pass http://unix:/run/gunicorn_portfolio.sock;
    }
}
