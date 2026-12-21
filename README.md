# Abdel Aziz Mfossa - Personal Portfolio & Custom URL Shortener

<img src="portfolio/static/portfolio/images/landing%20page.png" alt="Portfolio Preview" width="800">

Welcome to the source code of my personal portfolio and blog. I am Abdel Aziz Mfossa, a Google Workspace Engineer, Automation Enthusiast, and Lead of GDG Yaoundé.

This dynamic website is built with **Django** and **Tailwind CSS**, designed to showcase my projects, articles, speaking engagements, and expertise in Cloud Engineering and Automation. It also includes a built-in Custom URL Shortener.

## Key Features

*   **Dynamic Content Management:** Easily manage Skills, Experiences, Projects, Medium Articles, YouTube Videos, and Events directly from the Django Admin Panel.
*   **Custom URL Shortener (`/shortener`):** A custom-built linking tool to create, track, and manage branded short links (e.g., `abdelmfossa.com/spotify`), completely replacing the need for services like Bitly.
*   **Modern UI/UX:** Built with Tailwind CSS, featuring a responsive design, smooth animations, glassmorphism effects, and a fully functional Dark/Light mode toggle.
*   **Integrated Contact Flow:** Native Django contact form (messages stored and managed in the Admin Panel), protected against spam bots by **Google reCAPTCHA v2 Invisible**, plus direct Google Calendar booking integration.
*   **SEO Optimized:** Includes dynamic OpenGraph meta tags for beautiful social media link previews.
*   **Security Focused:** Obfuscated Django Admin URL via environment variables to prevent brute-force attacks on the default `/admin` path, and server-side reCAPTCHA verification on the contact form.
*   **Production Ready:** Configured with Whitenoise, Gunicorn, python-dotenv, and comes with Nginx and Systemd configuration templates for easy VPS deployment.

## Tech Stack

*   **Backend:** Python 3.11, Django 5.2
*   **Frontend:** HTML5, Tailwind CSS (via CDN), Lucide Icons
*   **Anti-spam:** Google reCAPTCHA v2 Invisible
*   **Database:** SQLite (Development) / Ready for PostgreSQL (Production)
*   **Deployment:** Gunicorn, Nginx, Systemd, Whitenoise (Static Files)

## Local Development Setup

Follow these steps to run the project locally on your machine.

### Prerequisites
*   Python 3.11+
*   Git

### Installation Steps

1.  **Clone the repository:**
    ```bash
    git clone https://github.com/AbdelMfossa/portfolio.git
    cd portfolio
    ```

2.  **Create and activate a virtual environment:**
    ```bash
    python3 -m venv venv
    source venv/bin/activate  # On Windows use `venv\Scripts\activate`
    ```

3.  **Install dependencies:**
    ```bash
    pip install -r requirements.txt
    ```

4.  **Set up environment variables:**
    Copy the `.env.example` file to create your local `.env` file:
    ```bash
    cp .env.example .env
    ```
    *(Ensure you set a unique path for `ADMIN_URL` and set `DEBUG=True` for local development. The reCAPTCHA keys can be left empty locally: see [Contact Form Protection](#contact-form-protection-recaptcha).)*

5.  **Run database migrations:**
    ```bash
    python manage.py migrate
    ```

6.  **Create a superuser (for admin access):**
    ```bash
    python manage.py createsuperuser
    ```

7.  **Start the development server:**
    ```bash
    python manage.py runserver
    ```

8.  **Access the application:**
    *   Website: `http://127.0.0.1:8000/`
    *   Admin Panel: `http://127.0.0.1:8000/<ADMIN_URL>` (the value defined in your `.env`)

9.  **Run the tests:**
    ```bash
    python manage.py test portfolio
    ```

## Contact Form Protection (reCAPTCHA)

The contact form (`/contact`) uses **Google reCAPTCHA v2 Invisible**: legitimate visitors see nothing, and a challenge (image selection) is only displayed when Google considers the submission suspicious. Every submission is then verified server-side against Google's `siteverify` API before the message is saved: requests without a token, with an invalid token, or when Google cannot be reached are rejected.

### Configuration

1.  Go to the [reCAPTCHA Admin Console](https://www.google.com/recaptcha/admin) and register a new site:
    *   **Type:** reCAPTCHA v2 → *Invisible reCAPTCHA badge*
    *   **Domains:** `abdelmfossa.com` (and `localhost` / `127.0.0.1` if you want to test locally)
2.  Add the generated keys to your `.env` file:
    ```env
    RECAPTCHA_SITE_KEY=your-site-key
    RECAPTCHA_SECRET_KEY=your-secret-key
    ```
3.  Restart the application (`sudo systemctl restart gunicorn_portfolio` in production).

| Variable | Description |
| --- | --- |
| `RECAPTCHA_SITE_KEY` | Public key, rendered in the contact page HTML. |
| `RECAPTCHA_SECRET_KEY` | Private key, used server-side only. **Never commit it.** |

> **Note:** If either key is missing, reCAPTCHA is automatically **disabled** and the form works without protection. This is convenient for local development, but make sure both keys are set in production.

The implementation lives in `portfolio/forms.py` (server-side verification), `portfolio/views.py` and `portfolio/templates/portfolio/contact.html` (invisible widget). Google requires the reCAPTCHA badge (bottom-right corner) to remain visible, unless you display the reCAPTCHA branding text instead.

## Deployment (Ubuntu VPS)

This project includes configuration files for deploying on an Ubuntu VPS using Nginx and Gunicorn.

Check the `deployment/` directory for detailed configuration templates:
*   `deployment/gunicorn_portfolio.service`: Systemd service configuration
*   `deployment/gunicorn_portfolio.socket`: Systemd socket configuration
*   `deployment/abdelmfossa.com`: Nginx server block configuration
*   `deployment/README.md`: Step-by-step instructions for server configuration and SSL setup (Certbot).

> **Reminder:** On the server, set `DEBUG=False` and fill in `RECAPTCHA_SITE_KEY` / `RECAPTCHA_SECRET_KEY` in the production `.env`, then restart Gunicorn.

## License

This project is open-source and available under the [MIT License](LICENSE). Feel free to use it as inspiration for your own portfolio!

## Contact & Connections

*   **Website:** [abdelmfossa.com](https://abdelmfossa.com)
*   **LinkedIn:** [linkedin.com/in/AbdelMfossa](https://linkedin.com/in/AbdelMfossa)
*   **YouTube:** [@abdelmfossa](https://youtube.com/@abdelmfossa)
*   **Medium:** [@abdelmfossa](https://medium.com/@abdelmfossa)
*   **GitHub:** [github.com/AbdelMfossa](https://github.com/AbdelMfossa)
*   **Twitter:** [@abdelmfossa](https://twitter.com/abdelmfossa)
