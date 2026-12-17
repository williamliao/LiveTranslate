"""Live source controls; settings saved only after successful switch."""
from PyQt6.QtCore import QSettings, QTimer
from PyQt6.QtGui import QAction, QActionGroup
from PyQt6.QtWidgets import QMenu, QMessageBox

def _settings():
    return QSettings('LiveTranslate-Glossary', 'BrowserAudio')

def selected_browser_audio(config):
    return _settings().value('browser_audio_enabled', bool(config.get('browser_audio', {}).get('enabled', False)), type=bool)

def install_audio_menu(menu, live_trans, config):
    audio = live_trans._audio
    sub = QMenu('Audio source / 音訊來源', menu); menu.addMenu(sub)
    group = QActionGroup(sub); group.setExclusive(True)
    actions = []
    for mode, title in ((False, 'Windows WASAPI'), (True, 'Browser tab audio')):
        a = QAction(title, group); a.setCheckable(True); sub.addAction(a); actions.append((mode,a))
    sub.addSeparator(); label = sub.addAction(''); label.setEnabled(False)
    detail = sub.addAction(''); detail.setEnabled(False)
    def refresh():
        s = audio.snapshot(); current = s['mode']=='browser'
        for mode,a in actions:
            a.setChecked(mode==current); a.setEnabled(not s['pending'])
        label.setText('Switching (waiting for ASR queue)' if s['pending'] else 'Active: '+s['mode'])
        if s['error']: detail.setText(s['error'])
        elif current:
            b=audio.browser.snapshot(); detail.setText(('Receiving' if b['connected'] else 'Waiting for tab')+f" | RX {b['frames']} | RMS {b['rms']:.3f}")
        else: detail.setText('Windows audio input')
        if not s['pending'] and not s['error'] and selected_browser_audio(config)!=current:
            settings=_settings(); settings.setValue('browser_audio_enabled',current); settings.sync()
    def choose(mode):
        if mode and not config.get('browser_subtitle',{}).get('enabled',False):
            QMessageBox.warning(None,'LiveTranslate','Enable browser_subtitle in config.yaml first.'); refresh(); return
        audio.request(mode); refresh()
    for mode,a in actions: a.triggered.connect(lambda checked,m=mode: choose(m) if checked else None)
    timer=QTimer(sub); timer.timeout.connect(refresh); timer.start(500); sub.aboutToShow.connect(refresh); refresh()
    return sub
