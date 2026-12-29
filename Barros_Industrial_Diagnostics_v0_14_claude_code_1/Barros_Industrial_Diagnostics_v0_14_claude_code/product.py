"""Name and version of the program: the only place where they are written.

The Android page and its manifest hold the name as plain text; test_product.py compares them with this file.
The folder of the technician's notes, the database files and the Android package keep their first names on purpose:
a new version must find the notes, and Android must accept it as an update.
"""
NAME = 'FirstCheck'
VERSION = '0.14'
CREDIT = 'Created by Daniel Barros'
TITLE = f'{NAME} {VERSION}'
