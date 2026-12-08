"""SnapTask's visual system, with vector glyphs drawn at the current DPI."""
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / 'assets'

STYLE = '''
QWidget { color:#172B32; }
QMainWindow, QDialog, QWidget#canvas { background:#F5F7F8; }
QDialog#reminderCard { background:#FFFFFF; border:1px solid #CFDDDD; }
QLabel#title { font-size:@TITLE@pt; font-weight:750; color:#12292E; }
QLabel#subtitle { font-size:@SUBTITLE@pt; font-weight:700; color:#12292E; }
QLabel#muted { color:#506369; }
QLabel#tag { color:#167568; font-weight:700; }
QLabel#shortcut { color:#3D675E; background:#FFFFFF; border:1px solid #D9E9E4; border-radius:5px; padding:3px 6px; }
QLabel#modeBadge { color:#296157; background:#DFEEE9; border-radius:7px; padding:4px 8px; }
QLabel#taskTitle { font-weight:650; }
QLabel#completedTitle { color:#526C64; }
QLabel#dueLate { color:#A03A29; font-weight:600; }
QFrame#surface, QScrollArea#surface { background:white; border:1px solid #DBE4E4; border-radius:12px; }
QFrame#capture { background:#EAF4F0; border:1px solid #D6E7E1; border-radius:12px; }
QFrame#toast { background:#EAF4F0; border:1px solid #C8E3D9; border-radius:9px; }
QFrame#taskRow { background:#FFFFFF; border:1px solid #DFE7E7; border-radius:9px; }
QFrame#completedRow { background:#EDF5F1; border:1px solid #D6E7DF; border-radius:9px; }
QFrame#nextRow { background:#F1F7F5; border-radius:8px; }
QFrame#segment { background:#E8EEEE; border-radius:8px; }
QFrame#divider { color:#E0E9E8; }
QPushButton { background:#FFFFFF; border:1px solid #CFDCDD; border-radius:7px; padding:7px 12px; }
QPushButton:hover { background:#ECF5F2; border-color:#A7C8BF; }
QPushButton:pressed { background:#DAEBE5; }
QPushButton:focus { border:1px solid #238776; }
QPushButton:disabled { color:#677E80; background:#E9EEEE; border-color:#DDE5E4; }
QPushButton#primary { background:#116F61; color:white; font-weight:700; border:1px solid #116F61; }
QPushButton#primary:hover { background:#0C5C50; border-color:#0C5C50; }
QPushButton#primary:pressed { background:#094C43; }
QPushButton#primary:focus { border:2px solid #073E35; padding:6px 11px; }
QPushButton#primary:disabled { background:#DEE9E6; color:#4E6863; border-color:#DEE9E6; }
QPushButton#link { background:transparent; color:#116F61; border:1px solid transparent; padding:5px 7px; }
QPushButton#link:hover { background:#E1F0EB; }
QPushButton#link:focus { border-color:#238776; }
QPushButton#danger { background:transparent; color:#9E402F; border:1px solid transparent; }
QPushButton#danger:hover { background:#F9ECE9; }
QPushButton#segmentButton { background:transparent; color:#425B60; border:1px solid transparent; padding:5px 11px; }
QPushButton#segmentButton:checked { background:white; border-color:#CFDDDC; color:#125D52; font-weight:700; }
QPushButton#segmentButton:focus { border-color:#238776; }
QPushButton#help { padding:0; font-size:9pt; font-weight:750; background:rgba(18,98,85,18); border:1px solid rgba(18,98,85,58); border-radius:10px; color:rgba(13,81,72,176); }
QPushButton#help:hover, QPushButton#help:focus { background:#DCEFE9; color:#12594C; border-color:#53A092; }
QLineEdit,QTextEdit,QDateTimeEdit,QComboBox { background:white; border:1px solid #C9D7D8; border-radius:7px; padding:6px 9px; selection-background-color:#D7EFE8; selection-color:#142D2B; }
QLineEdit:focus,QTextEdit:focus,QDateTimeEdit:focus,QComboBox:focus { border-color:#238776; }
QComboBox,QDateTimeEdit { padding-right:24px; }
QComboBox::drop-down,QDateTimeEdit::drop-down { subcontrol-origin:padding; subcontrol-position:top right; width:23px; border:0; }
QComboBox::down-arrow,QDateTimeEdit::down-arrow { image:url("@ASSETS@/chevron.svg"); width:12px; height:12px; }
QComboBox QAbstractItemView { background:white; border:1px solid #CFDCDD; selection-background-color:#DCEFE9; selection-color:#172B32; padding:3px; }
QListWidget,QScrollArea { background:transparent; border:0; outline:0; }
QListWidget::item { background:transparent; }
QScrollBar:vertical { background:#EEF3F2; border:0; width:9px; margin:2px; border-radius:3px; }
QScrollBar::handle:vertical { background:#ADBFBE; border-radius:3px; min-height:22px; }
QScrollBar::handle:vertical:hover { background:#769A93; }
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical { height:0; }
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical { background:transparent; }
QCheckBox,QRadioButton { spacing:7px; padding:4px 0; }
QCheckBox::indicator { width:19px; height:19px; image:url("@ASSETS@/check-empty.svg"); }
QCheckBox::indicator:hover { image:url("@ASSETS@/check-hover.svg"); }
QCheckBox::indicator:checked { image:url("@ASSETS@/check-on.svg"); }
QCheckBox#completeBox::indicator { width:22px; height:22px; }
QCheckBox:focus,QRadioButton:focus { background:#E3F2ED; }
QToolTip { background:#203B3A; color:white; border:0; padding:6px; }
QMenu { background:white; border:1px solid #D5E1DF; padding:4px; }
QMenu::item { padding:6px 18px; }
QMenu::item:selected { background:#E6F3EE; color:#12594C; }
'''

def stylesheet(size):
    return (STYLE.replace('@ASSETS@', ASSETS.as_posix())
                 .replace('@TITLE@', str(size+12)).replace('@SUBTITLE@', str(size+3)))
