# FILE: tradepanel/strategies/__init__.py

import os
import importlib
import logging

logger = logging.getLogger(__name__)

# This dynamically imports all .py files in the current directory that don't start with an underscore.
# This action triggers the @BaseStrategy.register_strategy() decorator in each file.
strategies_dir = os.path.dirname(__file__)
for filename in os.listdir(strategies_dir):
    if filename.endswith(".py") and not filename.startswith("_"):
        module_name = filename[:-3]
        try:
            # The full module path is tradepanel.strategies.module_name
            importlib.import_module(f".{module_name}", package=__name__)
            logger.debug(f"Successfully imported and registered strategies from: {module_name}")
        except Exception as e:
            logger.error(f"Failed to import strategy module {module_name}: {e}")

# The following import is to make the BaseStrategy class easily available
# to other parts of the application if they need it. It is safe now because
# the submodules (like s00bs.py) have already been loaded.
from .base import BaseStrategy