# Spotter Fuel API

Django backend API that calculates driving distance and route geometry between two US locations, plans fuel stops for a vehicle with a 500-mile range and 10 MPG, and estimates fuel costs using truckstop CSV data.

## Setup

1. Create and activate a virtual environment, then install dependencies (`django`, `requests`).
2. Ensure `fuel-prices-for-be-assessment.csv` is in the project root next to `manage.py`.
3. Run the development server:

```bash
python manage.py runserver