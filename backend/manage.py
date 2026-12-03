#!/usr/bin/env python
"""Django management utility for Recruitment & Staffing CRM."""

import os
import sys

try:
    import pymysql

    pymysql.install_as_MySQLdb()
except ImportError:
    pass


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
