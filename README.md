# DreamHomes

A rental platform for Pakistan, built with React, FastAPI and PostgreSQL. Tenants search and apply for homes, landlords manage listings, and admins approve them. It also has a rent estimator, personal recommendations and a search assistant that understands Roman Urdu.

![The assistant answering a Roman Urdu search, using sample data](docs/assistant.png)

## Features

**Tenants**
- Search and filter listings, save favourites, apply and leave reviews
- Chat with landlords in real time over WebSockets

**Landlords**
- Add listings with Cloudinary image uploads and submit them for approval
- Manage applications, and renew listings when they expire after 30 days

**Admins**
- Approve or reject listings, and block users

**Accounts**
- Email OTP verification, password reset and JWT login

## The smart features

| Feature | How it works |
| --- | --- |
| Rent estimator | A scikit-learn Random Forest using city, area, bedrooms, bathrooms, furnishing and parking |
| Recommendations | K-Nearest Neighbours (cosine distance) compares live listings with the tenant's favourites |
| Search assistant | Rule-based parsing of city, budget (`50k`, `1 lakh`), bedrooms and property type in English and Roman Urdu |

**About the rent estimator:** the model is trained on 10,000 *synthetic* listings generated in `backend/train_model.py`, not on real market data. It shows the full pipeline from training to API, but its prices are not real valuations. The range it shows is a fixed 8% either side of the estimate.

## Tech stack

React, Vite, Tailwind CSS · FastAPI, SQLAlchemy, APScheduler · PostgreSQL · scikit-learn · Cloudinary

## Run it

You need Python 3.11 or newer, Node.js and PostgreSQL.

```bash
# Backend: http://127.0.0.1:8000 (API docs at /docs)
cd backend
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # then fill in your values
uvicorn app.main:app --reload
```

```bash
# Frontend: http://localhost:5173
cd frontend
npm install
npm run dev
```

Tables are created on first start. To make the first admin, sign up normally, then set that user's `role` to `ADMIN` in the database.

## Project structure

```text
backend/
  app/routers/      auth, properties, applications, chat, reviews, admin, notifications
  app/models.py     database tables
  train_model.py    trains the rent model
frontend/
  src/pages/        one file per page
  src/components/   shared components, including the assistant
```

## Author

**Yaqoob Samoon** · [GitHub](https://github.com/Yaqoob-Samoon) · [LinkedIn](https://www.linkedin.com/in/yaqoob-samoon-2a981a265/)
