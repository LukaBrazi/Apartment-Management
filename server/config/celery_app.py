# Imports
import logging.config
import os

import environ
from celery import Celery
from celery.signals import setup_logging


# Initialize environment variables
env = environ.Env()


# Set the default Django settings module for the 'celery' program.
os.environ.setdefault("DJANGO_SETTINGS_MODULE", env("DJANGO_SETTINGS_MODULE"))


# Create a Celery application instance named "skandi_apartments"
app = Celery("skandi_apartments")


# Configure Celery to use the settings from the Django settings module
app.config_from_object("django.conf:settings", namespace="CELERY")


# This automatically discovers and loads tasks defined in the Django app modules
app.autodiscover_tasks()


@setup_logging.connect
def use_django_logging(**kwargs):
    """Keep Django's LOGGING; Celery's own setup swallowed every line."""
    from django.conf import settings

    logging.config.dictConfig(settings.LOGGING)
