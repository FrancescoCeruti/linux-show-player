# This file is part of Linux Show Player
#
# Copyright 2018 Francesco Ceruti <ceppofrancy@gmail.com>
#
# Linux Show Player is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# Linux Show Player is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with Linux Show Player.  If not, see <http://www.gnu.org/licenses/>.

from PyQt6.QtCore import QT_TRANSLATE_NOOP, Qt
from PyQt6.QtWidgets import QGroupBox, QVBoxLayout

from lisp.core.properties import Property
from lisp.cues.cue import Cue, CueAction
from lisp.ui.settings.cue_settings import CueSettingsRegistry
from lisp.ui.settings.pages import SettingsPage
from lisp.ui.ui_utils import translate
from lisp.ui.widgets import CueActionComboBox


class GlobalActionCue(Cue):
    Name = QT_TRANSLATE_NOOP("CueName", "Global Action")
    Category = QT_TRANSLATE_NOOP("CueCategory", "Action cues")

    CueActions = (
        CueAction.Default,
        CueAction.Start,
        CueAction.Stop,
        CueAction.Pause,
        CueAction.Resume,
        CueAction.Interrupt,
    )

    action = Property(default=CueAction.Stop.value)
    icon = Property("action-stop")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = translate("CueName", self.Name)

    def __start__(self, fade=False):
        self.app.layout.execute_all(action=CueAction(self.action), quiet=True)


class GlobalActionCueSettings(SettingsPage):
    Name = QT_TRANSLATE_NOOP("SettingsPageName", "Action Settings")

    SupportedActions = [
        CueAction.Stop,
        CueAction.FadeOutStop,
        CueAction.Pause,
        CueAction.FadeOutPause,
        CueAction.Interrupt,
        CueAction.FadeOutInterrupt,
        CueAction.Resume,
        CueAction.FadeInResume,
    ]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.setLayout(QVBoxLayout())
        self.layout().setAlignment(Qt.AlignmentFlag.AlignTop)

        self.group = QGroupBox(self)
        self.group.setLayout(QVBoxLayout(self.group))
        self.layout().addWidget(self.group)

        self.actionCombo = CueActionComboBox(
            GlobalActionCueSettings.SupportedActions,
            mode=CueActionComboBox.Mode.Value,
            parent=self.group,
        )
        self.group.layout().addWidget(self.actionCombo)

        self.retranslateUi()

    def retranslateUi(self):
        self.group.setTitle(translate("GlobalActionCue", "Action"))

    def enableCheck(self, enabled):
        self.setGroupEnabled(self.group, enabled)

    def getSettings(self):
        if self.isGroupEnabled(self.group):
            return {"action": self.actionCombo.currentData()}

        return {}

    def loadSettings(self, settings):
        self.actionCombo.setCurrentItem(settings.get("action", ""))


CueSettingsRegistry().add(GlobalActionCueSettings, GlobalActionCue)
