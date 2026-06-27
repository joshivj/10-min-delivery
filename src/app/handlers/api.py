"""AWS Lambda entry point (Mangum added when deploying to Lambda)."""

from app import create_app

app = create_app()

# handler = Mangum(app, lifespan="off")  # enable with mangum dependency
