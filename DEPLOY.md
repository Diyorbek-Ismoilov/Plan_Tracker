# Internetga joylash (PythonAnywhere, bepul)

1. https://www.pythonanywhere.com da "Beginner" (bepul) hisob oching.
2. "Consoles" > "Bash" oching va kodni yuklang:
   `git clone <GitHub manzili> Plan_Tracker`
3. Konsolda:

       cd Plan_Tracker
       python3.13 -m venv .venv
       source .venv/bin/activate
       pip install -r requirements.txt

4. `nano .env` bilan fayl yarating (USERNAME o'rniga o'z nomingiz):

       DJANGO_SECRET_KEY=uzun-tasodifiy-matn
       DJANGO_DEBUG=false
       DJANGO_ALLOWED_HOSTS=USERNAME.pythonanywhere.com
       DJANGO_TIME_ZONE=Asia/Seoul
       CLIENT_IP_HEADER=HTTP_X_REAL_IP
       GEMINI_API_KEY=
       YOUTUBE_API_KEY=

5. `python manage.py migrate` va `python manage.py collectstatic`
6. "Web" > "Add a new web app" > "Manual configuration" > Python 3.13.
   - Virtualenv: `/home/USERNAME/Plan_Tracker/.venv`
   - Static files: URL `/static/`, papka `/home/USERNAME/Plan_Tracker/staticfiles`
   - WSGI faylini shunga almashtiring:

         import sys
         sys.path.insert(0, "/home/USERNAME/Plan_Tracker")
         from config.wsgi import application

   - "Force HTTPS" ni yoqing va "Reload" ni bosing.

Bepul sayt 1 oydan keyin o'chadi: "Web" sahifasida muddatini uzaytirib turing.
