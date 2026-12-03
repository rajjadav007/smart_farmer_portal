# Smart Farmer Support and Crop Advisory Portal

A web-based portal built with Django and MongoDB (via PyMongo) to support farmers, agricultural officers, and administrators with crop management, activity tracking, advisories, and notifications.

## Technology Stack

- **Backend:** Python 3.11, Django 5.2
- **Database:** MongoDB, PyMongo (direct MongoDB operations; no SQLite/Django ORM for application data)
- **Frontend:** HTML5, CSS3, Bootstrap 5, Bootstrap Icons, JavaScript, Chart.js (planned)
- **Utilities:** Pillow (image handling), python-dotenv (environment variables)

## Prerequisites

- Python 3.11+
- MongoDB Community Server (local `mongod` on `localhost:27017`) or MongoDB Atlas
- Git

## Installation & Setup

### 1. Clone the Repository

```bash
git clone <repository-url>
cd smart_farmer_portal
```

### 2. Virtual Environment Setup (Windows PowerShell)

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

*(On Command Prompt: `venv\Scripts\activate.bat`)*

### 3. Install Dependencies

```powershell
python -m pip install -r requirements.txt
```

### 4. MongoDB Installation & Startup (Windows)

1. Download and install **MongoDB Community Server** from the official MongoDB Download Center (include **MongoDB Compass** and **Install MongoDB as a Service**).
2. Verify or start the MongoDB Windows service (elevated PowerShell/CMD):
   ```powershell
   net start MongoDB
   ```
   Or run manually:
   ```powershell
   mongod --dbpath C:\data\db
   ```
3. Alternatively, set a MongoDB Atlas connection string in `.env` for `MONGODB_URI`.

### 5. Environment Variable Configuration

1. Copy `.env.example` to `.env`:
   ```powershell
   Copy-Item .env.example .env
   ```
2. Configure `.env`:
   ```env
   SECRET_KEY=your_django_secret_key
   DEBUG=True
   MONGODB_URI=mongodb://localhost:27017/
   MONGODB_DATABASE=smart_farmer_db
   ```

### 6. Check MongoDB Connection

```powershell
python -c "from config.database import check_mongodb_health; print(check_mongodb_health())"
```

### 7. Initialize MongoDB Collections & Indexes

Run the idempotent management command (safe to run multiple times; does not insert sample data or delete records):

```powershell
python manage.py init_mongodb
```

Collections initialized:
- `users` (indexes: unique `email`, `role`)
- `farmers` (index: `user_id`)
- `crops` (indexes: `(farmer_id, status)`, `expected_harvest_date`)
- `farm_activities` (indexes: `(farmer_id, activity_date)`, `crop_id`)
- `advisories` (indexes: `(officer_id, status)`, `(crop_name, status)`, `(valid_from, valid_until)`)
- `notifications` (index: `(user_id, is_read)`)

### 8. Start the Django Development Server

> **Note:** Do **not** run `python manage.py migrate` for application data, as MongoDB is used directly through PyMongo.

```powershell
python manage.py check
python manage.py runserver
```

Open `http://127.0.0.1:8000/` in your browser.

## Project Folder Structure

```text
smart_farmer_portal/
├── manage.py
├── requirements.txt
├── .env
├── .env.example
├── .gitignore
├── README.md
├── config/
│   ├── __init__.py
│   ├── settings.py
│   ├── urls.py
│   ├── database.py
│   ├── wsgi.py
│   └── asgi.py
├── accounts/
├── farmers/
├── crops/
├── activities/
├── advisories/
├── dashboard/
├── notifications/
├── templates/
│   ├── base.html
│   ├── includes/
│   ├── components/
│   ├── accounts/
│   ├── farmer/
│   ├── officer/
│   └── administrator/
├── static/
│   ├── css/style.css
│   ├── js/main.js
│   ├── images/
│   └── icons/
├── media/
│   └── crops/
└── utils/
    ├── __init__.py
    ├── db_service.py
    └── validators.py
```
