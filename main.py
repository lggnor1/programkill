"""
ProcessKiller_Qt.py

간단한 Qt GUI 프로세스 제어기 (Windows용)
- 실행 중인 프로세스 그룹(같은 실행 경로 또는 같은 이름) 표시
- 그룹별로 강제 종료(kill), 일시중지(suspend), 재개(resume) 기능
- 검색 필터, 새로고침, 관리자 권한 요구 안내

요구사항:
- Python 3.8+
- pip install psutil PyQt6

작성: ChatGPT (예시 코드, 사용 전에 테스트 및 책임은 사용자에게 있습니다)
"""

import sys
import os
import ctypes
import psutil
from PyQt6 import QtWidgets, QtCore
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QListWidget, QPushButton, QLineEdit,
    QLabel, QHBoxLayout, QVBoxLayout, QWidget, QMessageBox, QCheckBox
)

PROTECTED_NAMES = {"vanguard", "vgc", "riot", "xkeeper", "anti-cheat", "kernel"}
# 위 이름들을 포함하는 프로세스는 경고 후 건너뜀. 필요하면 수정/추가 가능.


def is_admin() -> bool:
    if os.name != 'nt':
        return os.geteuid() == 0
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ProcessKiller - Qt GUI")
        self.resize(800, 520)

        # Widgets
        self.filter_input = QLineEdit()
        self.filter_input.setPlaceholderText("프로세스 이름 또는 경로로 필터(예: chrome, C:\\Program Files)")
        self.filter_input.textChanged.connect(self.refresh_list)

        self.case_checkbox = QCheckBox("대소문자 구분")

        self.list_widget = QListWidget()
        self.list_widget.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)

        self.refresh_btn = QPushButton("새로고침")
        self.refresh_btn.clicked.connect(self.refresh_list)

        self.kill_btn = QPushButton("강제종료 (Kill)")
        self.kill_btn.clicked.connect(lambda: self.control_selected('kill'))

        self.suspend_btn = QPushButton("중지 (Suspend)")
        self.suspend_btn.clicked.connect(lambda: self.control_selected('suspend'))

        self.resume_btn = QPushButton("재개 (Resume)")
        self.resume_btn.clicked.connect(lambda: self.control_selected('resume'))

        self.info_label = QLabel("")

        # Layouts
        top_layout = QHBoxLayout()
        top_layout.addWidget(self.filter_input)
        top_layout.addWidget(self.case_checkbox)
        top_layout.addWidget(self.refresh_btn)

        btn_layout = QHBoxLayout()
        btn_layout.addWidget(self.kill_btn)
        btn_layout.addWidget(self.suspend_btn)
        btn_layout.addWidget(self.resume_btn)

        main_layout = QVBoxLayout()
        main_layout.addLayout(top_layout)
        main_layout.addWidget(self.list_widget)
        main_layout.addLayout(btn_layout)
        main_layout.addWidget(self.info_label)

        container = QWidget()
        container.setLayout(main_layout)
        self.setCentralWidget(container)

        # Internal mapping: display_text -> list of pids
        self.display_to_pids = {}

        # Timer to auto-refresh every 8 seconds (optional)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.refresh_list)
        self.timer.start(8000)

        # First load
        self.refresh_list()

    def refresh_list(self):
        # 저장된 선택 보존
        selected_displays = set(it.text() for it in self.list_widget.selectedItems())

        self.list_widget.clear()
        self.display_to_pids.clear()

        filter_text = self.filter_input.text().strip()
        case_sensitive = self.case_checkbox.isChecked()

        # 그룹화 기준: 우선 실행 파일 경로(exe), 없으면 프로세스 이름
        groups = {}  # key -> {'name': name, 'exe': exe, 'pids': [pid]}

        total_procs = 0
        for proc in psutil.process_iter(['pid', 'name']):
            try:
                pid = proc.info['pid']
                name = proc.info['name'] or ''
                try:
                    exe = proc.exe() or ''
                except (psutil.AccessDenied, psutil.NoSuchProcess, Exception):
                    exe = ''

                key = exe.lower() if exe else name.lower()
                if key not in groups:
                    groups[key] = {'name': name, 'exe': exe, 'pids': []}
                groups[key]['pids'].append(pid)
                total_procs += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        # Build display items
        for key, info in sorted(groups.items(), key=lambda x: x[1]['name'].lower()):
            name = info['name']
            exe = info['exe']
            pids = info['pids']
            count = len(pids)

            # Filter by user input
            match = True
            if filter_text:
                if case_sensitive:
                    match = (filter_text in name) or (filter_text in exe)
                else:
                    match = (filter_text.lower() in name.lower()) or (filter_text.lower() in exe.lower())

            if not match:
                continue

            if exe:
                display = f"{name} ({count}) - {exe}"
            else:
                display = f"{name} ({count})"

            self.display_to_pids[display] = pids
            self.list_widget.addItem(display)
            if display in selected_displays:
                items = self.list_widget.findItems(display, QtCore.Qt.MatchFlag.MatchExactly)
                if items:
                    items[0].setSelected(True)

        self.info_label.setText(f"그룹 수: {self.list_widget.count()}   총 프로세스 수: {total_procs}   (관리자: {'예' if is_admin() else '아니오'})")

    def control_selected(self, action: str):
        items = self.list_widget.selectedItems()
        if not items:
            QMessageBox.information(self, "선택 없음", "제어할 프로세스 그룹을 선택해주세요.")
            return

        if not is_admin():
            reply = QMessageBox.question(self, '관리자 권한 필요',
                                         '일부 프로세스는 관리자 권한이 필요합니다. 관리자 권한으로 재시작하시겠습니까?',
                                         QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            if reply == QMessageBox.StandardButton.Yes:
                self.restart_as_admin()
                return

        skipped = []
        results = []

        for it in items:
            display = it.text()
            pids = self.display_to_pids.get(display, [])
            if not pids:
                results.append((display, 'no pids'))
                continue

            # For each pid in group, attempt action
            for pid in pids:
                try:
                    p = psutil.Process(pid)
                    name = p.name()
                    lname = name.lower()
                    if any(token in lname for token in PROTECTED_NAMES):
                        skipped.append((pid, name))
                        continue

                    if action == 'kill':
                        p.kill()
                        results.append((pid, name, 'killed'))
                    elif action == 'suspend':
                        p.suspend()
                        results.append((pid, name, 'suspended'))
                    elif action == 'resume':
                        p.resume()
                        results.append((pid, name, 'resumed'))
                except psutil.NoSuchProcess:
                    results.append((pid, 'unknown', 'not found'))
                except psutil.AccessDenied:
                    results.append((pid, 'unknown', 'access denied'))
                except Exception as e:
                    results.append((pid, 'unknown', f'error: {e}'))

        summary_lines = []
        if results:
            for r in results[:50]:  # 최대 50줄만 미리 표시
                if len(r) == 3:
                    pid, name, res = r
                    summary_lines.append(f"{pid} - {name}: {res}")
                else:
                    summary_lines.append(str(r))
        if skipped:
            for pid, name in skipped:
                summary_lines.append(f"{pid} - {name}: 건너뜀(보호 가능성)")

        if not summary_lines:
            summary_lines = ['작업 없음']

        # 만약 결과가 많으면 파일로 저장할 수도 있지만 우선 메시지 박스로 보여줌
        QMessageBox.information(self, '작업 결과', '\n'.join(summary_lines))
        self.refresh_list()

    def restart_as_admin(self):
        if os.name != 'nt':
            QMessageBox.warning(self, '지원 안됨', '관리자 권한으로 재시작 기능은 Windows에서만 지원됩니다.')
            return

        params = ' '.join([f'"{arg}"' for arg in sys.argv[1:]])
        python_exe = sys.executable
        script = os.path.abspath(sys.argv[0])

        try:
            ctypes.windll.shell32.ShellExecuteW(None, "runas", python_exe, f'"{script}" {params}', None, 1)
            QtCore.QCoreApplication.quit()
        except Exception as e:
            QMessageBox.critical(self, '실패', f'관리자 권한 상승 실패: {e}')


def main():
    app = QApplication(sys.argv)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
