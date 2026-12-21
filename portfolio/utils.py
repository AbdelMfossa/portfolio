import ipaddress


def get_client_ip(request) -> str:
    """
    Retourne l'IP réelle du visiteur, validée, ou '' si inconnue/invalide.

    En production, Nginx (`include proxy_params`) écrase toujours `X-Real-IP` avec
    `$remote_addr` : c'est la seule source fiable. `X-Forwarded-For` n'est PAS lu,
    car son premier élément est fourni librement par le client (falsifiable).
    En dev (runserver sans proxy), on retombe sur REMOTE_ADDR.
    """
    for candidate in (request.META.get('HTTP_X_REAL_IP'), request.META.get('REMOTE_ADDR')):
        if not candidate:
            continue
        try:
            return str(ipaddress.ip_address(candidate.strip()))
        except ValueError:
            continue
    return ''
