import sys
import os
from pathlib import Path
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                               QHBoxLayout, QPushButton, QTabWidget, QTextEdit,
                               QLineEdit, QToolBar, QMessageBox, QStackedWidget, QSplitter, QInputDialog, QLabel,
                               QListWidget, QFileDialog, QListWidgetItem, QDialog, QProgressBar,
                               QGroupBox, QRadioButton, QButtonGroup)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage, QWebEngineSettings
from PySide6.QtCore import QUrl, Slot, QTimer, Qt, QThread, Signal
import csv
import urllib.request
import json

# ========================================
# 🔥 자동 업데이트 시스템 (통합 버전)
# ========================================

import subprocess
import tempfile
import requests
from packaging import version as pkg_version


class UpdateChecker(QThread):
    """GitHub에서 업데이트 확인하는 쓰레드"""
    update_available = Signal(dict)
    no_update = Signal()
    error_occurred = Signal(str)
    
    def __init__(self, current_version, repo_owner, repo_name):
        super().__init__()
        self.current_version = current_version
        self.repo_owner = repo_owner
        self.repo_name = repo_name
    
    def run(self):
        """업데이트 확인 실행"""
        try:
            url = f"https://api.github.com/repos/{self.repo_owner}/{self.repo_name}/releases/latest"
            print(f"🔍 [UPDATE] 업데이트 확인 중: {url}")
            
            response = requests.get(url, timeout=10)
            
            if response.status_code == 200:
                release_data = response.json()
                latest_version = release_data['tag_name'].replace('v', '').replace('V', '')
                
                print(f"📌 [UPDATE] 현재 버전: {self.current_version}")
                print(f"📌 [UPDATE] 최신 버전: {latest_version}")
                
                # 버전 비교
                if pkg_version.parse(latest_version) > pkg_version.parse(self.current_version):
                    # exe 파일 찾기
                    download_url = None
                    exe_filename = None
                    for asset in release_data['assets']:
                        if asset['name'].endswith('.exe'):
                            download_url = asset['browser_download_url']
                            exe_filename = asset['name']
                            break
                    
                    if download_url:
                        update_info = {
                            'update_available': True,
                            'latest_version': latest_version,
                            'download_url': download_url,
                            'exe_filename': exe_filename,
                            'release_notes': release_data.get('body', '업데이트 내역 없음')
                        }
                        print(f"✅ [UPDATE] 업데이트 발견: {latest_version}")
                        self.update_available.emit(update_info)
                    else:
                        print("⚠️ [UPDATE] exe 파일을 찾을 수 없음")
                        self.no_update.emit()
                else:
                    print("✅ [UPDATE] 최신 버전 사용 중")
                    self.no_update.emit()
            
            elif response.status_code == 404:
                print("⚠️ [UPDATE] Release를 찾을 수 없음 (저장소 또는 Release가 없음)")
                self.no_update.emit()
            else:
                print(f"⚠️ [UPDATE] API 응답 오류: {response.status_code}")
                self.no_update.emit()
        
        except Exception as e:
            error_msg = f"업데이트 확인 실패: {str(e)}"
            print(f"❌ [UPDATE] {error_msg}")
            self.error_occurred.emit(error_msg)


class UpdateDownloader(QThread):
    """업데이트 파일을 다운로드하는 쓰레드"""
    download_progress = Signal(int)  # 0-100
    download_complete = Signal(str)  # 다운로드된 파일 경로
    download_failed = Signal(str)
    
    def __init__(self, download_url, exe_filename):
        super().__init__()
        self.download_url = download_url
        self.exe_filename = exe_filename
    
    def run(self):
        """다운로드 실행"""
        try:
            print(f"⬇️ [UPDATE] 다운로드 시작: {self.download_url}")
            
            # 임시 폴더에 다운로드
            temp_dir = tempfile.gettempdir()
            save_path = os.path.join(temp_dir, self.exe_filename)
            
            response = requests.get(self.download_url, stream=True, timeout=30)
            total_size = int(response.headers.get('content-length', 0))
            
            downloaded = 0
            with open(save_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
                        downloaded += len(chunk)
                        if total_size > 0:
                            progress = int((downloaded / total_size) * 100)
                            self.download_progress.emit(progress)
            
            print(f"✅ [UPDATE] 다운로드 완료: {save_path}")
            self.download_complete.emit(save_path)
        
        except Exception as e:
            error_msg = f"다운로드 실패: {str(e)}"
            print(f"❌ [UPDATE] {error_msg}")
            self.download_failed.emit(error_msg)


def apply_update(new_exe_path):
    """
    업데이트 적용 - 현재 프로그램 종료 후 새 버전으로 교체
    
    Args:
        new_exe_path (str): 다운로드된 새 exe 파일 경로
    """
    try:
        current_exe = sys.executable
        print(f"🔄 [UPDATE] 현재 실행 파일: {current_exe}")
        print(f"🔄 [UPDATE] 새 실행 파일: {new_exe_path}")
        
        # 배치 스크립트 생성
        batch_script = f"""@echo off
chcp 65001 > nul
echo ⏳ 업데이트 적용 중...
timeout /t 2 /nobreak > nul
del /F /Q "{current_exe}" 2>nul
if exist "{current_exe}" (
    echo ❌ 기존 파일 삭제 실패
    timeout /t 3
    exit /b 1
)
move /Y "{new_exe_path}" "{current_exe}"
if not exist "{current_exe}" (
    echo ❌ 새 파일 이동 실패
    timeout /t 3
    exit /b 1
)
echo ✅ 업데이트 완료! 프로그램을 시작합니다...
timeout /t 1 /nobreak > nul
start "" "{current_exe}"
del "%~f0"
"""
        
        batch_path = os.path.join(os.path.dirname(current_exe), "colosseum_update.bat")
        
        with open(batch_path, 'w', encoding='utf-8') as f:
            f.write(batch_script)
        
        print(f"📝 [UPDATE] 배치 스크립트 생성: {batch_path}")
        
        # 배치 파일 실행 후 현재 프로그램 종료
        subprocess.Popen(['cmd', '/c', batch_path], 
                         creationflags=subprocess.CREATE_NO_WINDOW)
        
        print("🔄 [UPDATE] 업데이트 배치 스크립트 실행됨")
        sys.exit(0)
    
    except Exception as e:
        print(f"❌ [UPDATE] 업데이트 적용 실패: {e}")
        raise


class UpdateDialog(QDialog):
    """업데이트 다이얼로그"""
    
    def __init__(self, update_info, current_version, parent=None):
        super().__init__(parent)
        self.update_info = update_info
        self.current_version = current_version
        self.downloaded_file_path = None
        self.init_ui()
    
    def init_ui(self):
        self.setWindowTitle("업데이트 가능")
        self.setModal(True)
        self.setMinimumWidth(500)
        
        layout = QVBoxLayout()
        layout.setSpacing(15)
        
        # 제목
        title_label = QLabel(f"🎉 새 버전이 있습니다!")
        title_font = title_label.font()
        title_font.setPointSize(14)
        title_font.setBold(True)
        title_label.setFont(title_font)
        layout.addWidget(title_label)
        
        # 버전 정보
        version_label = QLabel(
            f"<b>현재 버전:</b> {self.current_version}<br>"
            f"<b>최신 버전:</b> {self.update_info['latest_version']}"
        )
        layout.addWidget(version_label)
        
        # 업데이트 내역
        notes_label = QLabel("<b>업데이트 내역:</b>")
        layout.addWidget(notes_label)
        
        notes_text = QTextEdit()
        notes_text.setReadOnly(True)
        notes_text.setMaximumHeight(150)
        notes_text.setPlainText(self.update_info['release_notes'])
        layout.addWidget(notes_text)
        
        # 진행률 바
        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)
        
        # 상태 레이블
        self.status_label = QLabel("")
        self.status_label.setStyleSheet("color: #666;")
        layout.addWidget(self.status_label)
        
        # 버튼
        button_layout = QHBoxLayout()
        
        self.update_btn = QPushButton("⬇️ 지금 업데이트")
        self.update_btn.setStyleSheet("""
            QPushButton {
                background-color: #2196F3;
                color: white;
                border: none;
                border-radius: 5px;
                padding: 10px 20px;
                font-size: 13px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #1976D2;
            }
            QPushButton:disabled {
                background-color: #ccc;
            }
        """)
        self.update_btn.clicked.connect(self.start_download)
        button_layout.addWidget(self.update_btn)
        
        self.later_btn = QPushButton("나중에")
        self.later_btn.setStyleSheet("""
            QPushButton {
                background-color: #757575;
                color: white;
                border: none;
                border-radius: 5px;
                padding: 10px 20px;
                font-size: 13px;
            }
            QPushButton:hover {
                background-color: #616161;
            }
        """)
        self.later_btn.clicked.connect(self.reject)
        button_layout.addWidget(self.later_btn)
        
        layout.addLayout(button_layout)
        
        self.setLayout(layout)
    
    def start_download(self):
        """다운로드 시작"""
        self.update_btn.setEnabled(False)
        self.later_btn.setEnabled(False)
        self.progress_bar.setVisible(True)
        self.status_label.setText("다운로드 중...")
        
        # 다운로드 쓰레드 시작
        self.downloader = UpdateDownloader(
            self.update_info['download_url'],
            self.update_info['exe_filename']
        )
        self.downloader.download_progress.connect(self.on_download_progress)
        self.downloader.download_complete.connect(self.on_download_complete)
        self.downloader.download_failed.connect(self.on_download_failed)
        self.downloader.start()
    
    def on_download_progress(self, progress):
        """다운로드 진행률 업데이트"""
        self.progress_bar.setValue(progress)
        self.status_label.setText(f"다운로드 중... {progress}%")
    
    def on_download_complete(self, file_path):
        """다운로드 완료"""
        from PySide6.QtCore import QTimer
        
        self.downloaded_file_path = file_path
        self.status_label.setText("✅ 다운로드 완료! 업데이트를 적용합니다...")
        self.progress_bar.setValue(100)
        
        # 1초 후 업데이트 적용
        QTimer.singleShot(1000, self.apply_update_now)
    
    def on_download_failed(self, error_msg):
        """다운로드 실패"""
        self.status_label.setText(f"❌ {error_msg}")
        self.update_btn.setEnabled(True)
        self.later_btn.setEnabled(True)
        self.progress_bar.setVisible(False)
        
        QMessageBox.critical(self, "다운로드 실패", error_msg)
    
    def apply_update_now(self):
        """업데이트 적용"""
        try:
            apply_update(self.downloaded_file_path)
        except Exception as e:
            QMessageBox.critical(
                self,
                "업데이트 실패",
                f"업데이트 적용 중 오류가 발생했습니다:\n\n{str(e)}"
            )
            self.update_btn.setEnabled(True)
            self.later_btn.setEnabled(True)

# ========================================
# 자동 업데이트 시스템 끝
# ========================================


CURRENT_VERSION = "2.6.0"
GITHUB_REPO_OWNER = "Colosseum-developer"  # ⚠️ 변경 필수!
GITHUB_REPO_NAME = "colosseum-version"     # ⚠️ 변경 필수!


class CustomWebEnginePage(QWebEnginePage):
    """커스텀 웹 엔진 페이지 - 새 창을 새 탭으로 열기"""
    
    def __init__(self, profile, parent=None):
        super().__init__(profile, parent)
        self.main_window = None
        self.browser_widget = None
    
    def set_main_window(self, main_window):
        """메인 윈도우 설정"""
        self.main_window = main_window
    
    def set_browser_widget(self, browser_widget):
        """브라우저 위젯 설정"""
        self.browser_widget = browser_widget
    
    def createWindow(self, window_type):
        """새 창 요청 시 새 탭으로 열기"""
        if self.main_window:
            # 새 브라우저 탭 생성
            new_browser_widget = self.main_window.add_browser_tab_and_return()
            if new_browser_widget:
                return new_browser_widget.browser.page()
        return None


class BrowserWidget(QWidget):
    """브라우저 위젯 - 폼 제출 및 POST 요청 완벽 지원"""
    
    # 클래스 변수로 프로필 공유 (모든 브라우저 탭이 같은 프로필 사용)
    _shared_profile = None
    
    @classmethod
    def get_shared_profile(cls):
        """공유 프로필 가져오기 (쿠키 영구 저장 + 모든 웹 기능 활성화)"""
        if cls._shared_profile is None:
            # 사용자 홈 디렉토리에 프로필 저장
            profile_path = os.path.join(str(Path.home()), '.kwangandjang_browser')
            os.makedirs(profile_path, exist_ok=True)
            
            # 영구 프로필 생성
            cls._shared_profile = QWebEngineProfile("KwangAndJangProfile")
            cls._shared_profile.setPersistentStoragePath(profile_path)
            cls._shared_profile.setCachePath(os.path.join(profile_path, 'cache'))
            
            # 쿠키를 디스크에 저장하도록 설정
            cls._shared_profile.setPersistentCookiesPolicy(
                QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies
            )
            
            # HTTP 캐시 설정 (디스크 캐시)
            cls._shared_profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.DiskHttpCache)
            cls._shared_profile.setHttpCacheMaximumSize(100 * 1024 * 1024)  # 100MB
            
            # 웹 엔진 설정 - 모든 웹 기능 활성화
            settings = cls._shared_profile.settings()
            
            # JavaScript 관련 설정 (폼 제출에 필수)
            settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.AllowWindowActivationFromJavaScript, True)
            
            # 로컬 스토리지 및 데이터베이스 (세션 유지에 필수)
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
            
            # HTML5 기능 활성화
            settings.setAttribute(QWebEngineSettings.WebAttribute.XSSAuditingEnabled, False)  # XSS 감사 비활성화 (호환성)
            settings.setAttribute(QWebEngineSettings.WebAttribute.DnsPrefetchEnabled, True)
            
            # 폼 자동완성 및 입력 관련
            settings.setAttribute(QWebEngineSettings.WebAttribute.AutoLoadImages, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, True)
            
            # 콘텐츠 및 미디어
            settings.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
            settings.setAttribute(QWebEngineSettings.WebAttribute.AllowRunningInsecureContent, True)
            
            # 기타 유용한 설정
            settings.setAttribute(QWebEngineSettings.WebAttribute.ErrorPageEnabled, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled, True)
            
            # 폼 제출 및 POST 요청 활성화 (중요!)
            settings.setAttribute(QWebEngineSettings.WebAttribute.FocusOnNavigationEnabled, True)
            
            # HTML5 날짜/시간 입력 필드 활성화 (날짜 선택 달력 아이콘 지원)
            # 참고: QWebEngine은 Chromium 기반이므로 기본적으로 지원됨
            # 추가 설정이 필요한 경우를 대비한 명시적 활성화
            settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
        
        return cls._shared_profile
    
    def __init__(self, default_url=None, main_window=None):
        super().__init__()
        self.default_url = default_url or "https://kwangandjang.com/knjpms/pages/index.php"
        self.main_window = main_window
        self.init_ui()
    
    def init_ui(self):
        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        
        # 상단 툴바
        toolbar = QToolBar()
        toolbar.setMovable(False)
        
        # 뒤로가기 버튼
        back_btn = QPushButton("◀")
        back_btn.setMinimumHeight(35)
        back_btn.setMinimumWidth(45)
        back_btn.setToolTip("뒤로가기")
        back_btn.clicked.connect(self.go_back)
        toolbar.addWidget(back_btn)
        
        # 앞으로가기 버튼
        forward_btn = QPushButton("▶")
        forward_btn.setMinimumHeight(35)
        forward_btn.setMinimumWidth(45)
        forward_btn.setToolTip("앞으로가기")
        forward_btn.clicked.connect(self.go_forward)
        toolbar.addWidget(forward_btn)
        
        # 홈 버튼
        home_btn = QPushButton("🏠")
        home_btn.setMinimumHeight(35)
        home_btn.setMinimumWidth(45)
        home_btn.setToolTip("홈")
        home_btn.clicked.connect(self.go_home)
        toolbar.addWidget(home_btn)
        
        # 주소창
        self.url_bar = QLineEdit()
        self.url_bar.setPlaceholderText("URL을 입력하세요...")
        self.url_bar.setMinimumHeight(35)
        self.url_bar.returnPressed.connect(self.navigate_to_url)
        toolbar.addWidget(self.url_bar)
        
        # 새로고침 버튼 (오른쪽)
        reload_btn = QPushButton("⟳")
        reload_btn.setMinimumHeight(35)
        reload_btn.setMinimumWidth(45)
        reload_btn.setToolTip("새로고침")
        reload_btn.clicked.connect(self.reload_page)
        toolbar.addWidget(reload_btn)
        
        # 새 탭 버튼 (오른쪽)
        new_tab_btn = QPushButton("➕")
        new_tab_btn.setMinimumHeight(35)
        new_tab_btn.setMinimumWidth(45)
        new_tab_btn.setToolTip("새 탭")
        new_tab_btn.clicked.connect(self.open_new_tab)
        toolbar.addWidget(new_tab_btn)
        
        layout.addWidget(toolbar)
        
        # 웹 뷰 - 영구 프로필 사용
        profile = self.get_shared_profile()
        self.browser = QWebEngineView()
        
        # 커스텀 페이지 생성 (새 창을 탭으로 열기)
        page = CustomWebEnginePage(profile, self.browser)
        page.set_browser_widget(self)
        if self.main_window:
            page.set_main_window(self.main_window)
        self.browser.setPage(page)
        
        # 시그널 연결
        self.browser.urlChanged.connect(self.update_url_bar)
        self.browser.loadFinished.connect(self.on_load_finished)
        self.browser.loadProgress.connect(self.on_load_progress)
        self.browser.loadStarted.connect(self.on_load_started)
        
        layout.addWidget(self.browser)
        
        self.setLayout(layout)
        
        # 기본 페이지 로드
        self.browser.setUrl(QUrl(self.default_url))
    
    def navigate_to_url(self):
        """주소창에 입력된 URL로 이동"""
        url = self.url_bar.text()
        if not url.startswith('http'):
            url = 'https://' + url
        self.browser.setUrl(QUrl(url))
    
    def update_url_bar(self, url):
        """주소창 업데이트"""
        self.url_bar.setText(url.toString())
    
    def go_back(self):
        """뒤로가기"""
        if self.browser.history().canGoBack():
            self.browser.back()
    
    def go_forward(self):
        """앞으로가기"""
        if self.browser.history().canGoForward():
            self.browser.forward()
    
    def reload_page(self):
        """새로고침"""
        self.browser.reload()
    
    def go_home(self):
        """홈으로 이동"""
        self.browser.setUrl(QUrl(self.default_url))
    
    @Slot()
    def on_load_started(self):
        """페이지 로드 시작"""
        pass
    
    @Slot(bool)
    def on_load_finished(self, ok):
        """페이지 로드 완료"""
        if ok:
            current_url = self.browser.url().toString()
            
            # p_ltrnew.php 페이지가 로드되면 버튼 클릭 감지 스크립트 주입
            if 'p_ltrnew.php' in current_url:
                print(f"📄 p_ltrnew.php 페이지 로드 완료")
                print(f"🔍 버튼 클릭 감지 스크립트 주입 중...")
                self.inject_button_click_detector()
    
    @Slot(int)
    def on_load_progress(self, progress):
        """페이지 로드 진행률"""
        pass
    
    def open_new_tab(self):
        """새 탭 열기 (메인 윈도우의 add_browser_tab 호출)"""
        if self.main_window:
            self.main_window.add_browser_tab()
    
    def inject_button_click_detector(self):
        """p_ltrnew.php 페이지에 버튼 클릭 감지 스크립트 주입"""
        inject_script = """
        (function() {
            try {
                // 이미 주입되었는지 확인
                if (window.__button_detector_injected) {
                    return 'already_injected';
                }
                window.__button_detector_injected = true;
                
                // btn_confirm 버튼 찾기
                var btnConfirm = document.getElementById('btn_confirm');
                
                if (btnConfirm) {
                    console.log('✅ btn_confirm 버튼 찾음!');
                    
                    // 원래 onclick 함수 저장
                    var originalFunction = window.btn_confirm_onclick;
                    
                    if (originalFunction) {
                        // 전역 함수를 래핑
                        window.btn_confirm_onclick = function() {
                            console.log('🔘 btn_confirm_onclick 함수 호출 감지!');
                            
                            // 원래 함수 실행
                            var result = originalFunction.apply(this, arguments);
                            
                            // "마지막으로 저장됨" 문구를 감지하는 MutationObserver 설정
                            console.log('👀 "마지막으로 저장됨" 문구 감지 시작...');
                            
                            var observer = new MutationObserver(function(mutations) {
                                mutations.forEach(function(mutation) {
                                    mutation.addedNodes.forEach(function(node) {
                                        if (node.nodeType === Node.TEXT_NODE || node.nodeType === Node.ELEMENT_NODE) {
                                            var text = node.textContent || node.innerText || '';
                                            
                                            // "마지막으로 저장됨" 문구 확인
                                            if (text.includes('마지막으로 저장됨') || text.includes('저장됨')) {
                                                console.log('✅ "마지막으로 저장됨" 문구 발견!');
                                                console.log('📝 발견된 텍스트:', text);
                                                
                                                // 2초 후 완료 신호 전송
                                                setTimeout(function() {
                                                    console.log('✅ 작업 완료 - 탭 닫기 신호 전송');
                                                    window.__work_completed = true;
                                                    observer.disconnect(); // observer 정리
                                                }, 2000);
                                            }
                                        }
                                    });
                                });
                            });
                            
                            // body 전체를 감시
                            observer.observe(document.body, {
                                childList: true,
                                subtree: true,
                                characterData: true
                            });
                            
                            // 10초 후에도 문구가 안 나타나면 observer 자동 해제 (메모리 누수 방지)
                            setTimeout(function() {
                                if (!window.__work_completed) {
                                    console.log('⚠️ 10초 내에 "마지막으로 저장됨" 문구를 찾지 못함');
                                    observer.disconnect();
                                }
                            }, 10000);
                            
                            return result;
                        };
                        
                        return 'success';
                    } else {
                        console.log('⚠️ btn_confirm_onclick 함수를 찾을 수 없음');
                        return 'function_not_found';
                    }
                } else {
                    console.log('❌ btn_confirm 버튼을 찾을 수 없음');
                    return 'button_not_found';
                }
            } catch (e) {
                console.error('❌ 스크립트 주입 오류:', e);
                return 'error: ' + e.message;
            }
        })();
        """
        
        def handle_injection_result(result):
            print(f"📝 스크립트 주입 결과: {result}")
            if result == 'success':
                print("✅ 버튼 클릭 감지 준비 완료!")
                print("👀 '마지막으로 저장됨' 문구를 감지하여 탭을 닫습니다")
                # 주기적으로 작업 완료 확인
                self.check_work_completion()
            elif result == 'button_not_found':
                print("⚠️ btn_confirm 버튼을 찾을 수 없습니다.")
            elif result == 'function_not_found':
                print("⚠️ btn_confirm_onclick 함수를 찾을 수 없습니다.")
            elif result == 'already_injected':
                print("ℹ️ 이미 스크립트가 주입되어 있습니다.")
                # 이미 주입되어 있으면 작업 완료 체크 시작
                self.check_work_completion()
            else:
                print(f"⚠️ 예상치 못한 결과: {result}")
        
        self.browser.page().runJavaScript(inject_script, handle_injection_result)
    
    def check_work_completion(self):
        """작업 완료 여부 확인 (0.5초마다 체크)"""
        check_script = """
        (function() {
            return window.__work_completed === true;
        })();
        """
        
        def handle_check(completed):
            if completed:
                print("=" * 60)
                print("✅ 작업 완료 감지!")
                print("🗑️ 탭을 닫습니다...")
                print("=" * 60)
                self.close_current_tab()
            else:
                # 아직 완료되지 않았으면 0.5초 후 다시 체크
                QTimer.singleShot(500, self.check_work_completion)
        
        self.browser.page().runJavaScript(check_script, handle_check)
    
    def close_current_tab(self):
        """현재 탭 닫기"""
        if self.main_window:
            for i in range(self.main_window.tab_widget.count()):
                if self.main_window.tab_widget.widget(i) == self:
                    print(f"✅ 탭 {i+1} 자동 닫기")
                    self.main_window.tab_widget.removeTab(i)
                    self.main_window.statusBar().showMessage("작업 완료 - 탭이 자동으로 닫혔습니다")
                    break


class NoticeWidget(QWidget):
    """공지사항 위젯"""
    
    def __init__(self):
        super().__init__()
        self.init_ui()
    
    def init_ui(self):
        layout = QVBoxLayout()
        layout.setContentsMargins(10, 10, 10, 10)
        
        # 공지사항 제목
        title_label = QTextEdit()
        title_label.setReadOnly(True)
        title_label.setMaximumHeight(60)
        title_label.setHtml("""
        <div style='text-align: center; background-color: #f0f0f0; padding: 10px; border-radius: 5px;'>
            <h2 style='margin: 0; color: #333;'>📢 공지사항</h2>
        </div>
        """)
        layout.addWidget(title_label)
        
        # 공지사항 내용
        self.notice_content = QTextEdit()
        self.notice_content.setReadOnly(True)
        
        # 미리 작성된 공지사항 (간소화)
        notice_text = """
        <style>
            body { 
                font-family: 'Malgun Gothic', sans-serif; 
                line-height: 1.8;
                padding: 20px;
            }
            .notice-box { 
                background-color: #fff3cd; 
                border-left: 4px solid #ffc107;
                padding: 20px;
                border-radius: 5px;
                margin-bottom: 20px;
            }
            h3 { 
                color: #2c3e50; 
                margin-top: 0;
            }
            ul {
                padding-left: 25px;
            }
            li {
                margin: 8px 0;
            }
        </style>
        
        <div class='notice-box'>
            <h3>⚡ 자동 탭 닫기 기능</h3>
            <p><strong>p_ltrnew.php</strong> 페이지에서 전송 버튼 클릭 후 "마지막으로 저장됨" 문구가 나타나면 자동으로 탭이 닫힙니다.</p>
        </div>
        
        <h3>📌 주요 기능</h3>
        <ul>
            <li><strong>브라우저</strong>: 웹 페이지 탐색 및 탭 관리</li>
            <li><strong>세션 유지</strong>: 쿠키 영구 저장으로 로그인 상태 유지</li>
            <li><strong>크기 조절</strong>: 제어창과 화면창 경계선 드래그</li>
            <li><strong>하위 메뉴</strong>: 국문/해외 초안, 국내/해외 OA 바로가기</li>
        </ul>
        
        <p style='text-align: center; color: #7f8c8d; margin-top: 30px; font-size: 13px;'>
            💬 문의: admin@kwangandjang.com
        </p>
        """
        
        self.notice_content.setHtml(notice_text)
        layout.addWidget(self.notice_content)
        
        self.setLayout(layout)




class CrawlingThread(QThread):
    """크롤링을 백그라운드에서 수행하는 스레드"""
    finished = Signal(dict)  # 크롤링 완료 시그널
    error = Signal(str)  # 에러 시그널
    progress = Signal(str)  # 진행상황 시그널
    
    # Google Sheets CSV URLs
    ADDRESS_CSV_URL = 'https://docs.google.com/spreadsheets/d/e/2PACX-1vQIlFrHKg51ZYjO4Xb8MyRxjD3ydD_jcWg6aEko5PcuMsF9sNHJ0fgkb8WnQPYhTN_wcBSLqd9ejJby/pub?gid=0&single=true&output=csv'
    MANAGER_CSV_URL = 'https://docs.google.com/spreadsheets/d/e/2PACX-1vQIlFrHKg51ZYjO4Xb8MyRxjD3ydD_jcWg6aEko5PcuMsF9sNHJ0fgkb8WnQPYhTN_wcBSLqd9ejJby/pub?gid=721799577&single=true&output=csv'
    
    def __init__(self, browser_widget):
        super().__init__()
        self.browser_widget = browser_widget
        self.crawled_data = {}
        self.js_finished = False
        self.loop = None
    
    def run(self):
        """크롤링 실행"""
        try:
            print("🚀 [DEBUG] CrawlingThread.run() 시작")
            self.progress.emit("1차 크롤링 시작 - 웹페이지에서 데이터 추출 중...")
            
            # 1차 크롤링: 현재 페이지에서 데이터 추출
            self.crawl_current_page()
            
            # JavaScript 콜백이 완료될 때까지 대기 (최대 10초)
            print("⏳ [DEBUG] JavaScript 실행 대기 중...")
            timeout = 10  # 10초 타임아웃
            elapsed = 0
            while not self.js_finished and elapsed < timeout:
                self.msleep(100)  # 100ms 대기
                elapsed += 0.1
            
            if not self.js_finished:
                print("⚠️ [DEBUG] JavaScript 실행 타임아웃")
                self.error.emit("JavaScript 실행 타임아웃")
            else:
                print("✅ [DEBUG] crawl_current_page() 완료")
            
        except Exception as e:
            print(f"❌ [DEBUG] 크롤링 오류: {e}")
            import traceback
            traceback.print_exc()
            self.error.emit(f"크롤링 중 오류 발생: {str(e)}")
    
    def crawl_current_page(self):
        """현재 페이지에서 데이터 크롤링"""
        
        # 먼저 간단한 테스트 JavaScript로 연결 확인
        test_js = """
        (function() {
            console.log("JavaScript 실행됨!");
            return JSON.stringify({
                test: "success",
                url: window.location.href,
                title: document.title
            });
        })();
        """
        
        # JavaScript 코드로 웹페이지에서 데이터 추출
        js_code = """
        (function() {
            var data = {};
            
            console.log("크롤링 JavaScript 시작");
            
            // data-field 속성으로 데이터 추출
            function getDataField(fieldName) {
                var element = document.querySelector('[data-field="' + fieldName + '"]');
                if (element) {
                    var value = element.value || element.textContent || element.innerText || '';
                    console.log("필드 " + fieldName + " = " + value);
                    return value;
                }
                console.log("필드 " + fieldName + " 없음");
                return '';
            }
            
            // FOREIGN_ASSOCIATE
            data.FOREIGN_ASSOCIATE = getDataField('sent_date_type');
            
            // COUNTRY - OURREF 값의 뒤에서 3번째부터 2번째까지
            var ourrefElement = document.querySelector('#m_ref span');
            var ourref = ourrefElement ? ourrefElement.textContent || '' : '';
            console.log("OURREF = " + ourref);
            
            if (ourref.length >= 3) {
                data.COUNTRY = ourref.substring(ourref.length - 3, ourref.length - 1);
            } else {
                data.COUNTRY = '';
            }
            
            // OGAPPNUM
            data.OGAPPNUM = getDataField('officeref_json_apn');
            
            // YOURREF
            data.YOURREF = getDataField('yourref');
            
            // OURREF
            data.OURREF = ourref;
            
            // CLIENTREF
            data.CLIENTREF = getDataField('appref');
            
            // GRADE
            data.GRADE = getDataField('app_rating');
            
            // 2차 크롤링 필드들 (현재는 빈 값)
            data.OADUEDATE_CG = '';
            data.DEFAULT_COMMENT = '';
            data.OATYPE = '';
            data.CONTENT = '';
            data.RECENT_DATE = '';
            
            // CASE_MANAGER_KEY
            data.CASE_MANAGER_KEY = getDataField('paid_date_tz');
            
            console.log("크롤링 완료:", data);
            return JSON.stringify(data);
        })();
        """
        
        # 웹페이지에서 JavaScript 실행
        def callback(result):
            try:
                import json
                print(f"📥 [DEBUG] JavaScript 결과 수신")
                print(f"📥 [DEBUG] 결과 타입: {type(result)}")
                print(f"📥 [DEBUG] 결과 내용: {result}")
                
                if result is None:
                    print("⚠️ [DEBUG] JavaScript 결과가 None입니다")
                    self.crawled_data = {}
                else:
                    self.crawled_data = json.loads(result) if result else {}
                    print(f"✅ [DEBUG] JSON 파싱 완료: {list(self.crawled_data.keys())}")
                
                # Google Sheets에서 추가 데이터 조회
                self.progress.emit("Google Sheets에서 주소 정보 조회 중...")
                self.fetch_address_data()
                print("✅ [DEBUG] fetch_address_data() 완료")
                
                self.progress.emit("Google Sheets에서 매니저 정보 조회 중...")
                self.fetch_manager_data()
                print("✅ [DEBUG] fetch_manager_data() 완료")
                
                self.progress.emit("크롤링 완료!")
                print(f"🎉 [DEBUG] 최종 데이터: {self.crawled_data}")
                
                # 완료 플래그 설정
                self.js_finished = True
                
                print("📡 [DEBUG] finished 시그널 발송")
                self.finished.emit(self.crawled_data)
                
            except Exception as e:
                print(f"❌ [DEBUG] 콜백 오류: {e}")
                import traceback
                traceback.print_exc()
                self.js_finished = True
                self.error.emit(f"데이터 처리 중 오류: {str(e)}")
        
        # JavaScript 비동기 실행
        print("📤 [DEBUG] JavaScript 실행 요청")
        print(f"📤 [DEBUG] 브라우저 페이지: {self.browser_widget.browser.page()}")
        
        # 실제 JavaScript 실행
        self.browser_widget.browser.page().runJavaScript(js_code, callback)
        print("📤 [DEBUG] runJavaScript 호출 완료")
    
    def fetch_address_data(self):
        """Google Sheets에서 주소 데이터 조회"""
        try:
            foreign_associate = self.crawled_data.get('FOREIGN_ASSOCIATE', '')
            if not foreign_associate:
                return
            
            # CSV 다운로드 및 파싱
            response = urllib.request.urlopen(self.ADDRESS_CSV_URL)
            content = response.read().decode('utf-8')
            csv_reader = csv.DictReader(content.splitlines())
            
            # get_associate_data 함수 로직 구현
            for row in csv_reader:
                # 첫 번째 열(키)이 FOREIGN_ASSOCIATE와 일치하는지 확인
                key = list(row.values())[0] if row else ''
                if key == foreign_associate:
                    # ADDRESS1-4 추출
                    values = list(row.values())
                    if len(values) > 1:
                        self.crawled_data['ADDRESS1'] = values[1] if len(values) > 1 else ''
                        self.crawled_data['ADDRESS2'] = values[2] if len(values) > 2 else ''
                        self.crawled_data['ADDRESS3'] = values[3] if len(values) > 3 else ''
                        self.crawled_data['ADDRESS4'] = values[4] if len(values) > 4 else ''
                    break
                    
        except Exception as e:
            print(f"주소 데이터 조회 오류: {e}")
            # 오류 발생 시 빈 값으로 설정
            self.crawled_data['ADDRESS1'] = ''
            self.crawled_data['ADDRESS2'] = ''
            self.crawled_data['ADDRESS3'] = ''
            self.crawled_data['ADDRESS4'] = ''
    
    def fetch_manager_data(self):
        """Google Sheets에서 매니저 데이터 조회"""
        try:
            case_manager_key = self.crawled_data.get('CASE_MANAGER_KEY', '')
            if not case_manager_key:
                return
            
            # CSV 다운로드 및 파싱
            response = urllib.request.urlopen(self.MANAGER_CSV_URL)
            content = response.read().decode('utf-8')
            csv_reader = csv.reader(content.splitlines())
            
            # IPMANAGERINFO를 key로 사용하여 매니저 정보 조회
            rows = list(csv_reader)
            if len(rows) < 2:
                return
            
            headers = rows[0]
            
            # IPMANAGERINFO 열 찾기
            ipmanager_col_idx = None
            case_manager_col_idx = None
            email_col_idx = None
            
            for idx, header in enumerate(headers):
                if 'IPMANAGERINFO' in header:
                    ipmanager_col_idx = idx
                elif 'CASE_MANAGER' in header or 'NAME' in header:
                    case_manager_col_idx = idx
                elif 'EMAIL' in header or 'MANAGER_EMAIL' in header:
                    email_col_idx = idx
            
            # 데이터 행에서 매칭되는 행 찾기
            for row in rows[1:]:
                if len(row) > ipmanager_col_idx and row[ipmanager_col_idx] == case_manager_key:
                    if case_manager_col_idx is not None and len(row) > case_manager_col_idx:
                        self.crawled_data['CASE_MANAGER'] = row[case_manager_col_idx]
                    if email_col_idx is not None and len(row) > email_col_idx:
                        self.crawled_data['MANAGER_EMAIL'] = row[email_col_idx]
                    break
            
        except Exception as e:
            print(f"매니저 데이터 조회 오류: {e}")
            self.crawled_data['CASE_MANAGER'] = ''
            self.crawled_data['MANAGER_EMAIL'] = ''


class UserQuestionDialog(QDialog):
    """사용자에게 레터 옵션을 묻는 다이얼로그"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("레터 작성 옵션 선택")
        self.setModal(True)
        self.setMinimumWidth(500)
        
        self.answer_type = "a0b0c0"  # 기본값
        
        layout = QVBoxLayout()
        layout.setSpacing(20)
        
        # 제목
        title_label = QLabel("레터 작성을 위한 옵션을 선택해주세요")
        title_font = title_label.font()
        title_font.setPointSize(12)
        title_font.setBold(True)
        title_label.setFont(title_font)
        layout.addWidget(title_label)
        
        # Q1: 레터 유형 (필수)
        q1_group = QGroupBox("Q1. 레터 유형 (필수)")
        q1_layout = QVBoxLayout()
        self.q1_radio_group = QButtonGroup(self)
        
        self.q1_options = [
            ("선검토 레터", "a1"),
            ("인터뷰 요청", "a2"),
            ("최종 답변 제출", "a3"),
            ("해당 사항 없음", "a0")
        ]
        
        for i, (text, code) in enumerate(self.q1_options):
            radio = QRadioButton(f"({i+1}) {text}")
            radio.setProperty("code", code)
            self.q1_radio_group.addButton(radio, i)
            q1_layout.addWidget(radio)
        
        # 기본값 선택 (해당 사항 없음)
        self.q1_radio_group.button(3).setChecked(True)
        q1_group.setLayout(q1_layout)
        layout.addWidget(q1_group)
        
        # Q2: 대응방안 문구 추가 (선택)
        q2_group = QGroupBox("Q2. 대응방안 문구 추가 (선택)")
        q2_layout = QVBoxLayout()
        self.q2_radio_group = QButtonGroup(self)
        
        self.q2_options = [
            ("국내대리인 보정 및 의견", "b1"),
            ("국내대리인 의견(보정x)", "b2"),
            ("해외대리인 의견 동의(추가 의견x)", "b3"),
            ("해외대리인 의견 전반적으로 동의 + 추가 보정/의견", "b4"),
            ("해당 사항 없음", "b0")
        ]
        
        for i, (text, code) in enumerate(self.q2_options):
            radio = QRadioButton(f"({i+1}) {text}")
            radio.setProperty("code", code)
            self.q2_radio_group.addButton(radio, i)
            q2_layout.addWidget(radio)
        
        # 기본값 선택 (해당 사항 없음)
        self.q2_radio_group.button(4).setChecked(True)
        q2_group.setLayout(q2_layout)
        layout.addWidget(q2_group)
        
        # Q3: 기타 문구 추가 (선택)
        q3_group = QGroupBox("Q3. 기타 문구 추가 (선택)")
        q3_layout = QVBoxLayout()
        self.q3_radio_group = QButtonGroup(self)
        
        self.q3_options = [
            ("Terminal disclaimer 제출", "c1"),
            ("해당 사항 없음", "c0")
        ]
        
        for i, (text, code) in enumerate(self.q3_options):
            radio = QRadioButton(f"({i+1}) {text}")
            radio.setProperty("code", code)
            self.q3_radio_group.addButton(radio, i)
            q3_layout.addWidget(radio)
        
        # 기본값 선택 (해당 사항 없음)
        self.q3_radio_group.button(1).setChecked(True)
        q3_group.setLayout(q3_layout)
        layout.addWidget(q3_group)
        
        # 버튼
        button_layout = QHBoxLayout()
        button_layout.addStretch()
        
        self.ok_button = QPushButton("확인")
        self.ok_button.setMinimumWidth(100)
        self.ok_button.clicked.connect(self.accept)
        button_layout.addWidget(self.ok_button)
        
        self.cancel_button = QPushButton("취소")
        self.cancel_button.setMinimumWidth(100)
        self.cancel_button.clicked.connect(self.reject)
        button_layout.addWidget(self.cancel_button)
        
        layout.addLayout(button_layout)
        
        self.setLayout(layout)
    
    def get_answer_type(self):
        """선택된 옵션을 조합하여 answer_type 반환"""
        # Q1 답변
        q1_code = "a0"
        if self.q1_radio_group.checkedButton():
            q1_code = self.q1_radio_group.checkedButton().property("code")
        
        # Q2 답변
        q2_code = "b0"
        if self.q2_radio_group.checkedButton():
            q2_code = self.q2_radio_group.checkedButton().property("code")
        
        # Q3 답변
        q3_code = "c0"
        if self.q3_radio_group.checkedButton():
            q3_code = self.q3_radio_group.checkedButton().property("code")
        
        answer_type = f"{q1_code}{q2_code}{q3_code}"
        print(f"📋 [DEBUG] 선택된 answer_type: {answer_type}")
        print(f"  Q1: {q1_code}")
        print(f"  Q2: {q2_code}")
        print(f"  Q3: {q3_code}")
        
        return answer_type


class CrawlingDialog(QDialog):
    """크롤링 진행상황을 보여주는 다이얼로그"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("🔍 크롤링 진행 중")
        self.setMinimumWidth(400)
        self.setModal(True)
        
        layout = QVBoxLayout()
        
        # 진행상황 라벨
        self.status_label = QLabel("크롤링을 시작합니다...")
        self.status_label.setStyleSheet("font-size: 14px; padding: 10px;")
        layout.addWidget(self.status_label)
        
        # 프로그레스바
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)  # 무한 프로그레스
        layout.addWidget(self.progress_bar)
        
        self.setLayout(layout)
    
    def update_status(self, message):
        """상태 메시지 업데이트"""
        self.status_label.setText(message)


class ResultDialog(QDialog):
    """크롤링 결과를 보여주는 팝업"""
    
    def __init__(self, crawled_data, parent=None):
        super().__init__(parent)
        self.crawled_data = crawled_data  # 크롤링 데이터 저장
        self.parent_window = parent  # 부모 윈도우 참조
        self.setWindowTitle("📋 크롤링 결과")
        self.setMinimumSize(700, 500)
        
        layout = QVBoxLayout()
        
        # 제목
        title_label = QLabel("✅ 크롤링이 완료되었습니다!")
        title_label.setStyleSheet("font-size: 16px; font-weight: bold; padding: 10px; color: #27ae60;")
        layout.addWidget(title_label)
        
        # 결과 표시 영역
        result_text = QTextEdit()
        result_text.setReadOnly(True)
        result_text.setStyleSheet("""
            QTextEdit {
                background-color: #f8f9fa;
                border: 2px solid #dee2e6;
                border-radius: 5px;
                padding: 10px;
                font-family: 'Consolas', 'Monaco', monospace;
                font-size: 12px;
            }
        """)
        
        # 결과 데이터를 보기 좋게 포맷팅
        result_html = "<h3 style='color: #2c3e50;'>📊 추출된 데이터</h3><hr>"
        result_html += "<table style='width: 100%; border-collapse: collapse;'>"
        
        # Placeholder 순서대로 표시
        placeholder_order = [
            'FOREIGN_ASSOCIATE', 'ADDRESS1', 'ADDRESS2', 'ADDRESS3', 'ADDRESS4',
            'COUNTRY', 'OGAPPNUM', 'YOURREF', 'OURREF', 'CLIENTREF', 'GRADE',
            'CASE_MANAGER', 'MANAGER_EMAIL', 'OADUEDATE', 'DEFAULT_COMMENT',
            'OATYPE', 'CONTENT', 'RECENT_DATE'
        ]
        
        for key in placeholder_order:
            value = crawled_data.get(key, '')
            bg_color = '#e9ecef' if value else '#fff3cd'
            text_color = '#000' if value else '#856404'
            
            result_html += f"""
            <tr>
                <td style='padding: 8px; border: 1px solid #ddd; background-color: {bg_color}; font-weight: bold; width: 30%;'>
                    {key}
                </td>
                <td style='padding: 8px; border: 1px solid #ddd; color: {text_color};'>
                    {value if value else '<i>⚠️ 데이터 없음</i>'}
                </td>
            </tr>
            """
        
        result_html += "</table>"
        
        # Placeholder 사용법 안내
        result_html += "<br><h3 style='color: #2c3e50;'>🔖 Placeholder 사용법</h3><hr>"
        result_html += "<p style='color: #495057;'>Word 템플릿 파일을 드래그하면 placeholder가 자동으로 치환됩니다.</p>"
        result_html += "<div style='background-color: #e7f3ff; padding: 10px; border-left: 4px solid #2196F3; margin: 10px 0;'>"
        result_html += "<code style='color: #d32f2f;'>{{CLIENTREF}}</code> 또는 <code style='color: #d32f2f;'>{{ CLIENTREF }}</code> → 문서에서 실제 값으로 치환됩니다."
        result_html += "</div>"
        
        result_text.setHtml(result_html)
        layout.addWidget(result_text)
        
        # 버튼 레이아웃
        button_layout = QHBoxLayout()
        
        # Word 템플릿 생성 버튼
        create_word_btn = QPushButton("📄 Word 템플릿으로 문서 생성")
        create_word_btn.setStyleSheet("""
            QPushButton {
                background-color: #2196F3;
                color: white;
                border: none;
                border-radius: 5px;
                padding: 12px 30px;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #1976D2;
            }
        """)
        create_word_btn.clicked.connect(self.create_word_from_template)
        button_layout.addWidget(create_word_btn)
        
        button_layout.addStretch()
        
        # 닫기 버튼
        close_btn = QPushButton("✅ 확인")
        close_btn.setStyleSheet("""
            QPushButton {
                background-color: #27ae60;
                color: white;
                border: none;
                border-radius: 5px;
                padding: 12px 30px;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #229954;
            }
        """)
        close_btn.clicked.connect(self.accept)
        button_layout.addWidget(close_btn)
        
        layout.addLayout(button_layout)
        
        self.setLayout(layout)
    
    def create_word_from_template(self):
        """Word 템플릿 파일 선택 및 placeholder 치환"""
        print("📄 [DEBUG] Word 템플릿 생성 버튼 클릭됨")
        
        # 부모 윈도우에서 등록된 템플릿 가져오기
        if not hasattr(self.parent_window, 'document_templates') or not self.parent_window.document_templates:
            QMessageBox.warning(
                self,
                "⚠️ 템플릿 없음",
                "먼저 '문서 템플릿' 영역에 .docx 파일을 드래그하여 등록해주세요."
            )
            return
        
        templates = self.parent_window.document_templates
        print(f"📂 [DEBUG] 등록된 템플릿 수: {len(templates)}")
        
        # 템플릿이 여러 개인 경우 선택
        if len(templates) == 1:
            template_path = templates[0]
            print(f"📂 [DEBUG] 단일 템플릿 자동 선택: {template_path}")
        else:
            # 템플릿 선택 다이얼로그
            template_names = [os.path.basename(t) for t in templates]
            selected_name, ok = QInputDialog.getItem(
                self,
                "템플릿 선택",
                "사용할 템플릿을 선택하세요:",
                template_names,
                0,
                False
            )
            
            if not ok:
                print("❌ [DEBUG] 템플릿 선택 취소됨")
                return
            
            # 선택된 템플릿의 경로 찾기
            selected_index = template_names.index(selected_name)
            template_path = templates[selected_index]
            print(f"📂 [DEBUG] 선택된 템플릿: {template_path}")
        
        # 파일 존재 확인
        if not os.path.exists(template_path):
            QMessageBox.critical(
                self,
                "❌ 오류",
                f"템플릿 파일을 찾을 수 없습니다:\n\n{template_path}"
            )
            return
        
        # temp 폴더 경로 설정 (사용자 홈 디렉토리/colosseum_temp)
        home_dir = os.path.expanduser("~")
        temp_folder = os.path.join(home_dir, "colosseum_temp")
        
        # temp 폴더가 없으면 생성
        if not os.path.exists(temp_folder):
            os.makedirs(temp_folder)
            print(f"📁 [DEBUG] temp 폴더 생성됨: {temp_folder}")
        
        # 저장 파일명 생성: OURREF_letter_현재시간.docx
        from datetime import datetime
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        ourref = self.crawled_data.get('OURREF', 'output').replace('/', '_').replace('\\', '_').replace(' ', '_')
        filename = f"{ourref}_letter_{timestamp}.docx"
        save_path = os.path.join(temp_folder, filename)
        
        print(f"💾 [DEBUG] 자동 저장 경로: {save_path}")
        
        try:
            # Word 문서 처리
            from docx import Document
            
            print("📖 [DEBUG] Word 템플릿 불러오는 중...")
            doc = Document(template_path)
            
            print("🔄 [DEBUG] Placeholder 치환 시작...")
            replaced_count = self.replace_placeholders_in_doc(doc, self.crawled_data)
            
            print(f"💾 [DEBUG] 문서 저장 중... (치환된 placeholder: {replaced_count}개)")
            doc.save(save_path)
            
            print("✅ [DEBUG] Word 문서 생성 완료!")
            
            # 저장된 파일 자동으로 열기
            import platform
            system = platform.system()
            
            try:
                if system == 'Windows':
                    os.startfile(save_path)
                elif system == 'Darwin':  # macOS
                    import subprocess
                    subprocess.run(['open', save_path])
                else:  # Linux
                    import subprocess
                    subprocess.run(['xdg-open', save_path])
                
                print(f"📂 [DEBUG] 파일 열기 성공: {save_path}")
                
            except Exception as e:
                print(f"⚠️ [DEBUG] 파일 열기 오류: {e}")
            
            QMessageBox.information(
                self,
                "✅ 성공",
                f"Word 문서가 생성되고 열렸습니다!\n\n"
                f"📁 저장 폴더:\n{temp_folder}\n\n"
                f"📄 파일명:\n{filename}\n\n"
                f"템플릿: {os.path.basename(template_path)}\n"
                f"치환된 placeholder: {replaced_count}개"
            )
            
        except Exception as e:
            print(f"❌ [DEBUG] Word 문서 생성 오류: {e}")
            import traceback
            traceback.print_exc()
            QMessageBox.critical(
                self,
                "❌ 오류",
                f"Word 문서 생성 중 오류가 발생했습니다:\n\n{str(e)}"
            )
    
    def remove_conditional_sections(self, doc, answer_type):
        """
        answer_type에 따라 조건부 섹션을 삭제
        
        Args:
            doc: Word Document 객체
            answer_type: 'a1b2c1' 형태의 문자열
        """
        import re
        
        # answer_type에서 코드 추출 (예: 'a1b2c0' -> ['a1', 'b2', 'c0'])
        codes_in_answer = re.findall(r'[abc]\d', answer_type.lower())
        
        # 모든 가능한 섹션 코드 정의
        all_sections = ['a1', 'a2', 'a3', 'b1', 'b2', 'b3', 'b4', 'c1']
        
        # 삭제할 섹션 = 전체 섹션 - answer_type에 포함된 섹션
        sections_to_remove = [s for s in all_sections if s not in codes_in_answer]
        
        print(f"🔍 [DEBUG] answer_type: {answer_type}")
        print(f"📋 [DEBUG] 유지할 섹션: {codes_in_answer}")
        print(f"🗑️ [DEBUG] 삭제할 섹션: {sections_to_remove}")
        
        for section_code in sections_to_remove:
            start_marker = f'{{{{START_{section_code.upper()}}}}}'
            end_marker = f'{{{{END_{section_code.upper()}}}}}'
            
            self._remove_section_between_markers(doc, start_marker, end_marker)
        
        # 남아있는 START/END 마커들 제거
        for section_code in codes_in_answer:
            start_marker = f'{{{{START_{section_code.upper()}}}}}'
            end_marker = f'{{{{END_{section_code.upper()}}}}}'
            self._remove_markers(doc, start_marker, end_marker)
    
    def _remove_section_between_markers(self, doc, start_marker, end_marker):
        """START와 END 마커 사이의 모든 요소(단락, 표 등)를 삭제"""
        elements_to_remove = []
        inside_section = False
        
        # 문서의 body element 가져오기
        body = doc._body._element
        
        for element in body:
            # 단락인 경우
            if element.tag.endswith('p'):
                text = ''.join(node.text for node in element.iter() if node.text)
                
                if start_marker in text:
                    inside_section = True
                    elements_to_remove.append(element)
                    print(f"  🔹 {start_marker} 발견 - 삭제 시작")
                    continue
                
                if end_marker in text:
                    inside_section = False
                    elements_to_remove.append(element)
                    print(f"  🔹 {end_marker} 발견 - 삭제 종료")
                    continue
                
                if inside_section:
                    elements_to_remove.append(element)
            
            # 표인 경우
            elif element.tag.endswith('tbl'):
                if inside_section:
                    elements_to_remove.append(element)
        
        # 수집된 요소들 삭제
        for element in elements_to_remove:
            element.getparent().remove(element)
        
        if elements_to_remove:
            print(f"  ✅ {start_marker}~{end_marker} 섹션 삭제 완료 ({len(elements_to_remove)}개 요소)")
    
    def _remove_markers(self, doc, start_marker, end_marker):
        """START와 END 마커만 제거 (내용은 유지)"""
        for paragraph in doc.paragraphs:
            if start_marker in paragraph.text:
                paragraph.text = paragraph.text.replace(start_marker, '')
                print(f"  🧹 {start_marker} 마커 제거")
            if end_marker in paragraph.text:
                paragraph.text = paragraph.text.replace(end_marker, '')
                print(f"  🧹 {end_marker} 마커 제거")
    
    def replace_placeholders_in_doc(self, doc, data):
        """Word 문서의 모든 placeholder를 치환"""
        replaced_count = 0
        
        # 1. 조건부 섹션 처리: answer_type에 따라 불필요한 섹션 삭제
        if 'CONTENT' in data and data['CONTENT']:
            answer_type = data['CONTENT']
            # answer_type이 'a1b2c0' 같은 형식인지 확인
            if any(c in answer_type for c in ['a', 'b', 'c']):
                print("🔧 [DEBUG] 조건부 섹션 삭제 시작...")
                self.remove_conditional_sections(doc, answer_type)
                print("✅ [DEBUG] 조건부 섹션 삭제 완료\n")
        
        # 2. 단락(Paragraph)의 텍스트 치환
        for paragraph in doc.paragraphs:
            if self.replace_text_in_paragraph(paragraph, data):
                replaced_count += 1
        
        # 본문 표(Table)의 텍스트 치환
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    for paragraph in cell.paragraphs:
                        if self.replace_text_in_paragraph(paragraph, data):
                            replaced_count += 1
        
        # 헤더/푸터의 텍스트 및 표 치환 (모든 유형 포함)
        for section in doc.sections:
            # Word 문서에서 가능한 모든 헤더/푸터 유형 순회
            # None이 아닌 객체만 처리
            header_footers = [
                section.header,
                section.even_page_header,
                section.first_page_header,
                section.footer,
                section.even_page_footer,
                section.first_page_footer
            ]
            
            for hf in header_footers:
                if hf is None:
                    continue
                
                # 헤더/푸터 내의 단락 처리
                for paragraph in hf.paragraphs:
                    if self.replace_text_in_paragraph(paragraph, data):
                        replaced_count += 1
                
                # 헤더/푸터 내의 표 처리
                for table in hf.tables:
                    for row in table.rows:
                        for cell in row.cells:
                            for paragraph in cell.paragraphs:
                                if self.replace_text_in_paragraph(paragraph, data):
                                    replaced_count += 1
        
        print(f"🔄 [DEBUG] 총 {replaced_count}개의 paragraph에서 placeholder 치환됨 (헤더/푸터 포함)")
        return replaced_count
    
    def replace_text_in_paragraph(self, paragraph, data):
        """단락 내의 placeholder를 치환 (중괄호 1개/2개 모두 지원)"""
        any_replaced = False
        
        for placeholder, value in data.items():
            # 중괄호 2개 형식과 1개 형식 모두 지원
            search_texts = [
                f'{{{{{placeholder}}}}}',  # {{PLACEHOLDER}}
                f'{{{placeholder}}}'        # {PLACEHOLDER}
            ]
            
            replaced_this_placeholder = False
            
            for search_text in search_texts:
                # 1단계: 각 run에서 개별 치환 시도 (서식 보존)
                for run in paragraph.runs:
                    if search_text in run.text:
                        run.text = run.text.replace(search_text, str(value))
                        replaced_this_placeholder = True
                        any_replaced = True
                        print(f"  🔄 {placeholder} → {value} (run 개별 치환, 형식: {search_text})")
                
                # 2단계: 실패 시 전체 텍스트 재구성 (run이 분리된 경우)
                if not replaced_this_placeholder and search_text in paragraph.text:
                    full_text = ''.join([run.text for run in paragraph.runs])
                    if search_text in full_text:
                        new_text = full_text.replace(search_text, str(value))
                        if paragraph.runs:
                            paragraph.runs[0].text = new_text
                            for i in range(1, len(paragraph.runs)):
                                paragraph.runs[i].text = ''
                            replaced_this_placeholder = True
                            any_replaced = True
                            print(f"  🔄 {placeholder} → {value} (전체 재구성, 형식: {search_text})")
                
                # 이미 치환되었으면 다른 형식은 시도하지 않음
                if replaced_this_placeholder:
                    break
        
        return any_replaced



class MainWindow(QMainWindow):
    """메인 윈도우"""
    
    def __init__(self):
        super().__init__()
        self.browser_container = None  # 브라우저 컨테이너
        self.notice_widget = None  # 공지사항 위젯
        self.check_for_updates()  # 이 한 줄만!
        self.settings_text = """버튼 클릭으로 기능 전환
브라우저: 탭으로 여러 페이지 사용
공지사항: 시스템 정보 확인"""  # 설정 텍스트 저장
        self.browser_submenu_visible = True  # 브라우저 하위 메뉴 표시 상태
        self.document_templates = []  # 문서 템플릿 파일 경로 리스트
        self.init_ui()
    
    def init_ui(self):
        self.setWindowTitle("Colosseum Ver 2.0 - Kwang & Jang Intellectual Property Law Firm")
        self.setGeometry(100, 100, 1400, 800)
        
        # 중앙 위젯
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # 메인 레이아웃 (수평)
        main_layout = QHBoxLayout()
        main_layout.setContentsMargins(0, 0, 0, 0)
        
        # QSplitter 사용하여 크기 조절 가능하게 변경
        from PySide6.QtCore import Qt
        
        splitter = QSplitter(Qt.Orientation.Horizontal)
        
        # 왼쪽 제어창
        control_panel = self.create_control_panel()
        splitter.addWidget(control_panel)
        
        # 오른쪽 화면창 (스택 위젯으로 전환)
        self.stacked_widget = QStackedWidget()
        splitter.addWidget(self.stacked_widget)
        
        # 초기 비율 설정 (제어창:화면창 = 1:4)
        splitter.setSizes([250, 1000])
        
        main_layout.addWidget(splitter)
        
        central_widget.setLayout(main_layout)
        
        # 브라우저 컨테이너 생성 (탭 위젯 포함)
        self.browser_container = self.create_browser_container()
        self.stacked_widget.addWidget(self.browser_container)
        
        # 공지사항 위젯 생성
        self.notice_widget = NoticeWidget()
        self.stacked_widget.addWidget(self.notice_widget)
        
        # 초기에는 브라우저 표시
        self.stacked_widget.setCurrentWidget(self.browser_container)
        
        # 상태바
        self.statusBar().showMessage("준비 완료 - '마지막으로 저장됨' 문구 감지 자동 닫기 활성화됨")
    
    def create_browser_container(self):
        """브라우저 컨테이너 생성 (탭 위젯 포함)"""
        container = QWidget()
        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        
        # 탭 위젯 생성
        self.tab_widget = QTabWidget()
        self.tab_widget.setTabsClosable(True)
        self.tab_widget.tabCloseRequested.connect(self.close_tab)
        self.tab_widget.setDocumentMode(True)
        
        # temp 폴더 열기 버튼 추가 (탭바 오른쪽에 배치)
        open_temp_btn = QPushButton("📁 temp 폴더")
        open_temp_btn.setMaximumWidth(120)
        open_temp_btn.setStyleSheet("""
            QPushButton {
                background-color: #27ae60;
                color: white;
                border: none;
                border-radius: 3px;
                padding: 5px 10px;
                font-size: 11px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #229954;
            }
            QPushButton:pressed {
                background-color: #1e8449;
            }
        """)
        open_temp_btn.clicked.connect(self.open_temp_folder)
        open_temp_btn.setToolTip("생성된 레터가 저장되는 폴더를 엽니다")
        self.tab_widget.setCornerWidget(open_temp_btn, Qt.Corner.TopRightCorner)
        
        layout.addWidget(self.tab_widget)
        
        container.setLayout(layout)
        
        # 초기 브라우저 탭 추가
        self.add_browser_tab()
        
        return container
    
    def open_temp_folder(self):
        """temp 폴더 열기"""
        home_dir = os.path.expanduser("~")
        temp_folder = os.path.join(home_dir, "colosseum_temp")
        
        # temp 폴더가 없으면 생성
        if not os.path.exists(temp_folder):
            os.makedirs(temp_folder)
            print(f"📁 [DEBUG] temp 폴더 생성됨: {temp_folder}")
        
        print(f"📁 [DEBUG] temp 폴더 열기: {temp_folder}")
        
        # 운영체제별로 폴더 열기
        import platform
        system = platform.system()
        
        try:
            if system == 'Windows':
                os.startfile(temp_folder)
            elif system == 'Darwin':  # macOS
                import subprocess
                subprocess.run(['open', temp_folder])
            else:  # Linux
                import subprocess
                subprocess.run(['xdg-open', temp_folder])
            
            self.statusBar().showMessage(f"temp 폴더 열림: {temp_folder}", 3000)
            print("✅ [DEBUG] temp 폴더 열기 성공")
            
        except Exception as e:
            print(f"❌ [DEBUG] temp 폴더 열기 오류: {e}")
            QMessageBox.warning(
                self,
                "⚠️ 폴더 열기 실패",
                f"temp 폴더를 열 수 없습니다:\n\n{temp_folder}\n\n오류: {str(e)}"
            )
    
    def create_control_panel(self):
        """제어창 생성"""
        panel = QWidget()
        panel.setMinimumWidth(200)  # 최소 너비만 설정
        panel.setStyleSheet("""
            QWidget {
                background-color: #2c3e50;
            }
            QPushButton {
                background-color: #34495e;
                color: white;
                border: none;
                border-radius: 5px;
                padding: 15px;
                font-size: 14px;
                font-weight: bold;
                text-align: left;
            }
            QPushButton:hover {
                background-color: #3498db;
            }
            QPushButton:pressed {
                background-color: #2980b9;
            }
        """)
        
        layout = QVBoxLayout()
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)
        
        # 제목 + 설정 버튼 컨테이너 (고정 높이)
        title_container = QWidget()
        title_container.setFixedHeight(30)  # 고정 높이 설정
        title_container.setStyleSheet("background-color: #2c3e50;")  # 배경색 고정
        title_layout = QHBoxLayout()
        title_layout.setContentsMargins(10, 3, 10, 3)
        title_layout.setSpacing(8)
        
        # 제목 (QLabel로 변경하여 높이 고정)
        from PySide6.QtWidgets import QLabel
        from PySide6.QtCore import Qt
        
        title = QLabel("CONTROL PANEL")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("""
            QLabel {
                background-color: transparent;
                color: white;
                font-size: 14px;
                font-weight: 300;
                letter-spacing: 3px;
                font-family: 'Segoe UI Light', 'Helvetica Neue', 'Arial', sans-serif;
            }
        """)
        title_layout.addWidget(title)
        
        # 설정 버튼 (크기 축소)
        settings_btn = QPushButton("🔧")
        settings_btn.setFixedSize(24, 24)
        settings_btn.setToolTip("설정")
        settings_btn.clicked.connect(self.open_settings)
        settings_btn.setStyleSheet("""
            QPushButton {
                background-color: #34495e;
                color: white;
                border: 2px solid #95a5a6;
                border-radius: 12px;
                font-size: 12px;
            }
            QPushButton:hover {
                background-color: #3498db;
                border-color: #3498db;
            }
            QPushButton:pressed {
                background-color: #2980b9;
            }
        """)
        title_layout.addWidget(settings_btn)
        
        title_container.setLayout(title_layout)
        layout.addWidget(title_container)
        
        # 구분선
        separator1 = QWidget()
        separator1.setFixedHeight(2)
        separator1.setStyleSheet("background-color: #34495e;")
        layout.addWidget(separator1)
        
        # 브라우저 버튼 컨테이너 (버튼 + 접기/펼치기)
        browser_container = QWidget()
        browser_layout = QHBoxLayout()
        browser_layout.setContentsMargins(0, 0, 0, 0)
        browser_layout.setSpacing(0)
        
        # 브라우저 버튼 (메인) - 화면 전환용
        self.browser_btn = QPushButton("🌐  브라우저")
        self.browser_btn.setMinimumHeight(60)
        self.browser_btn.clicked.connect(self.show_browser)
        self.browser_btn.setToolTip("브라우저 화면 보기")
        browser_layout.addWidget(self.browser_btn, 4)  # 비율 4
        
        # 접기/펼치기 버튼
        self.toggle_btn = QPushButton("▼")
        self.toggle_btn.setMinimumHeight(60)
        self.toggle_btn.setMaximumWidth(50)
        self.toggle_btn.clicked.connect(self.toggle_browser_submenu)
        self.toggle_btn.setToolTip("하위 메뉴 접기/펼치기")
        self.toggle_btn.setStyleSheet("""
            QPushButton {
                background-color: #34495e;
                color: white;
                border: none;
                border-radius: 5px;
                font-size: 18px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #3498db;
            }
            QPushButton:pressed {
                background-color: #2980b9;
            }
        """)
        browser_layout.addWidget(self.toggle_btn, 1)  # 비율 1
        
        browser_container.setLayout(browser_layout)
        layout.addWidget(browser_container)
        
        # 브라우저 하위 버튼들 (들여쓰기 스타일)
        sub_button_style = """
            QPushButton {
                background-color: #34495e;
                color: #ecf0f1;
                border: none;
                border-radius: 3px;
                padding: 10px 10px 10px 25px;
                font-size: 13px;
                font-weight: normal;
                text-align: left;
                margin-left: 10px;
            }
            QPushButton:hover {
                background-color: #2980b9;
            }
            QPushButton:pressed {
                background-color: #1f618d;
            }
        """
        
        # 국문 초안 버튼
        self.kr_draft_btn = QPushButton("📝 국문 초안")
        self.kr_draft_btn.setMinimumHeight(45)
        self.kr_draft_btn.clicked.connect(lambda: self.open_browser_url("국문 초안"))
        self.kr_draft_btn.setToolTip("국문 초안 페이지로 이동")
        self.kr_draft_btn.setStyleSheet(sub_button_style)
        layout.addWidget(self.kr_draft_btn)
        
        # 해외 초안 버튼
        self.overseas_draft_btn = QPushButton("🌍 해외 초안")
        self.overseas_draft_btn.setMinimumHeight(45)
        self.overseas_draft_btn.clicked.connect(lambda: self.open_browser_url("해외 초안"))
        self.overseas_draft_btn.setToolTip("해외 초안 페이지로 이동")
        self.overseas_draft_btn.setStyleSheet(sub_button_style)
        layout.addWidget(self.overseas_draft_btn)
        
        # 국내 OA 버튼 (변경: KR OA → 국내 OA)
        self.kr_oa_btn = QPushButton("📋 국내 OA")
        self.kr_oa_btn.setMinimumHeight(45)
        self.kr_oa_btn.clicked.connect(lambda: self.open_browser_url("국내 OA"))
        self.kr_oa_btn.setToolTip("국내 OA 페이지로 이동")
        self.kr_oa_btn.setStyleSheet(sub_button_style)
        layout.addWidget(self.kr_oa_btn)
        
        # 해외 OA 버튼
        self.overseas_oa_btn = QPushButton("🌏 해외 OA")
        self.overseas_oa_btn.setMinimumHeight(45)
        self.overseas_oa_btn.clicked.connect(lambda: self.open_browser_url("해외 OA"))
        self.overseas_oa_btn.setToolTip("해외 OA 페이지로 이동")
        self.overseas_oa_btn.setStyleSheet(sub_button_style)
        layout.addWidget(self.overseas_oa_btn)
        
        # 등록 결정 보고서 버튼 (신규 추가)
        self.registration_report_btn = QPushButton("📄 등록 결정 보고서")
        self.registration_report_btn.setMinimumHeight(45)
        self.registration_report_btn.clicked.connect(lambda: self.open_browser_url("등록 결정 보고서"))
        self.registration_report_btn.setToolTip("등록 결정 보고서 페이지로 이동")
        self.registration_report_btn.setStyleSheet(sub_button_style)
        layout.addWidget(self.registration_report_btn)
        
        # 해외 레터 작성 버튼 - 크롤링 기능
        self.overseas_letter_btn = QPushButton("✉️ 해외 레터")
        self.overseas_letter_btn.setMinimumHeight(45)
        self.overseas_letter_btn.clicked.connect(self.start_overseas_letter_crawling)
        self.overseas_letter_btn.setToolTip("해외 레터 크롤링 시작")
        self.overseas_letter_btn.setStyleSheet(sub_button_style)
        layout.addWidget(self.overseas_letter_btn)
        
        # 보일러 플레이트 버튼 (신규 추가)
        self.boilerplate_btn = QPushButton("📋 보일러 플레이트")
        self.boilerplate_btn.setMinimumHeight(60)
        self.boilerplate_btn.clicked.connect(lambda: self.open_browser_url("보일러 플레이트"))
        self.boilerplate_btn.setToolTip("보일러 플레이트 페이지로 이동")
        layout.addWidget(self.boilerplate_btn)
        
        # 대시보드 버튼
        notice_btn = QPushButton("📊  대시보드")
        notice_btn.setMinimumHeight(60)
        notice_btn.clicked.connect(self.show_notice)
        notice_btn.setToolTip("대시보드 보기")
        layout.addWidget(notice_btn)
        
        # 문서 템플릿 섹션
        template_section = self.create_template_section()
        layout.addWidget(template_section)
        
        # 구분선
        separator2 = QWidget()
        separator2.setFixedHeight(2)
        separator2.setStyleSheet("background-color: #34495e;")
        layout.addWidget(separator2)
        
        # 공간 채우기 (이걸 먼저 추가해서 아래 내용들이 하단에 배치되게 함)
        layout.addStretch()
        
        # 정보 표시 (하단에 배치)
        self.info_widget = QTextEdit()
        self.info_widget.setReadOnly(True)
        self.info_widget.setMaximumHeight(180)
        self.info_widget.setStyleSheet("""
            background-color: #34495e; 
            color: #ecf0f1; 
            border: 1px solid #2c3e50;
            border-radius: 5px;
            padding: 10px;
        """)
        self.update_info_text()  # 초기 텍스트 설정
        layout.addWidget(self.info_widget)
        
        # 상세 공지사항 버튼 (하단에 배치)
        help_detail_btn = QPushButton("📢 상세 공지사항")
        help_detail_btn.setMinimumHeight(40)
        help_detail_btn.clicked.connect(self.show_help)
        help_detail_btn.setToolTip("상세 공지사항 보기")
        help_detail_btn.setStyleSheet("""
            QPushButton {
                background-color: #16a085;
                color: white;
                border: none;
                border-radius: 5px;
                padding: 10px;
                font-size: 13px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #1abc9c;
            }
            QPushButton:pressed {
                background-color: #138d75;
            }
        """)
        layout.addWidget(help_detail_btn)
        
        # 버전 정보 (최하단에 배치)
        version_info = QTextEdit()
        version_info.setReadOnly(True)
        version_info.setMaximumHeight(30)
        version_info.setStyleSheet("""
            background-color: transparent; 
            color: #95a5a6;
            border: none;
            font-size: 10px;
        """)
        version_info.setHtml("""
        <div style='text-align: center;'>
            v2.6.0 | Colosseum
        </div>
        """)
        layout.addWidget(version_info)
        
        panel.setLayout(layout)
        return panel
    
    def check_for_updates(self):
        print(f"🔍 업데이트 확인 중... (v{CURRENT_VERSION})")
        self.update_checker = UpdateChecker(CURRENT_VERSION, GITHUB_REPO_OWNER, GITHUB_REPO_NAME)
        self.update_checker.update_available.connect(self.on_update_available)
        self.update_checker.no_update.connect(self.on_no_update)
        self.update_checker.error_occurred.connect(self.on_update_error)
        self.update_checker.start()

    def on_update_available(self, update_info):
        dialog = UpdateDialog(update_info, CURRENT_VERSION, self)
        dialog.exec()

    def on_no_update(self):
        print(f"✅ 최신 버전 (v{CURRENT_VERSION})")
        self.statusBar().showMessage(f"최신 버전 사용 중 (v{CURRENT_VERSION})", 5000)

    def on_update_error(self, error_msg):
        print(f"⚠️ 업데이트 확인 실패: {error_msg}")

    def create_template_section(self):
        """문서 템플릿 드래그 앤 드롭 섹션 생성"""
        section = QWidget()
        section.setStyleSheet("background-color: #2c3e50;")
        section_layout = QVBoxLayout()
        section_layout.setContentsMargins(5, 5, 5, 5)
        section_layout.setSpacing(5)
        
        # 섹션 제목
        title_label = QLabel("📄 문서 템플릿")
        title_label.setStyleSheet("""
            QLabel {
                color: #ecf0f1;
                font-size: 12px;
                font-weight: bold;
                padding: 5px;
            }
        """)
        section_layout.addWidget(title_label)
        
        # 드래그 앤 드롭 영역
        self.drop_area = QLabel("여기에 .docx 파일을\n드래그 & 드롭")
        self.drop_area.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.drop_area.setMinimumHeight(80)
        self.drop_area.setMaximumHeight(80)
        self.drop_area.setStyleSheet("""
            QLabel {
                background-color: #34495e;
                color: #95a5a6;
                border: 2px dashed #7f8c8d;
                border-radius: 5px;
                font-size: 11px;
            }
        """)
        self.drop_area.setAcceptDrops(True)
        self.drop_area.dragEnterEvent = self.drag_enter_event
        self.drop_area.dropEvent = self.drop_event
        self.drop_area.dragLeaveEvent = self.drag_leave_event
        section_layout.addWidget(self.drop_area)
        
        # 파일 목록
        self.template_list = QListWidget()
        self.template_list.setMaximumHeight(120)
        self.template_list.setStyleSheet("""
            QListWidget {
                background-color: #34495e;
                color: #ecf0f1;
                border: 1px solid #2c3e50;
                border-radius: 3px;
                font-size: 10px;
                padding: 2px;
            }
            QListWidget::item {
                padding: 3px;
                border-bottom: 1px solid #2c3e50;
            }
            QListWidget::item:selected {
                background-color: #3498db;
            }
        """)
        section_layout.addWidget(self.template_list)
        
        # 버튼 레이아웃
        button_layout = QHBoxLayout()
        button_layout.setSpacing(3)
        
        # 선택 삭제 버튼
        remove_btn = QPushButton("선택 삭제")
        remove_btn.setMaximumHeight(25)
        remove_btn.clicked.connect(self.remove_selected_template)
        remove_btn.setStyleSheet("""
            QPushButton {
                background-color: #e74c3c;
                color: white;
                border: none;
                border-radius: 3px;
                padding: 3px;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #c0392b;
            }
        """)
        button_layout.addWidget(remove_btn)
        
        # 전체 삭제 버튼
        clear_btn = QPushButton("전체 삭제")
        clear_btn.setMaximumHeight(25)
        clear_btn.clicked.connect(self.clear_all_templates)
        clear_btn.setStyleSheet("""
            QPushButton {
                background-color: #95a5a6;
                color: white;
                border: none;
                border-radius: 3px;
                padding: 3px;
                font-size: 10px;
            }
            QPushButton:hover {
                background-color: #7f8c8d;
            }
        """)
        button_layout.addWidget(clear_btn)
        
        section_layout.addLayout(button_layout)
        section.setLayout(section_layout)
        return section
    
    def drag_enter_event(self, event):
        """드래그 진입 시 이벤트"""
        if event.mimeData().hasUrls():
            # .docx 파일이 있는지 확인
            valid_file = False
            for url in event.mimeData().urls():
                if url.toLocalFile().lower().endswith('.docx'):
                    valid_file = True
                    break
            
            if valid_file:
                event.acceptProposedAction()
                self.drop_area.setStyleSheet("""
                    QLabel {
                        background-color: #3498db;
                        color: white;
                        border: 2px dashed #2980b9;
                        border-radius: 5px;
                        font-size: 11px;
                        font-weight: bold;
                    }
                """)
    
    def drag_leave_event(self, event):
        """드래그 떠날 때 이벤트"""
        self.drop_area.setStyleSheet("""
            QLabel {
                background-color: #34495e;
                color: #95a5a6;
                border: 2px dashed #7f8c8d;
                border-radius: 5px;
                font-size: 11px;
            }
        """)
    
    def drop_event(self, event):
        """파일 드롭 시 이벤트"""
        # 스타일 원래대로
        self.drop_area.setStyleSheet("""
            QLabel {
                background-color: #34495e;
                color: #95a5a6;
                border: 2px dashed #7f8c8d;
                border-radius: 5px;
                font-size: 11px;
            }
        """)
        
        files = [url.toLocalFile() for url in event.mimeData().urls()]
        added_count = 0
        duplicate_count = 0
        invalid_count = 0
        
        for file_path in files:
            if not file_path.lower().endswith('.docx'):
                invalid_count += 1
                continue
            
            # 중복 확인
            if file_path in self.document_templates:
                duplicate_count += 1
                continue
            
            # 파일 추가
            self.document_templates.append(file_path)
            file_name = os.path.basename(file_path)
            self.template_list.addItem(f"📄 {file_name}")
            added_count += 1
        
        # 결과 메시지
        messages = []
        if added_count > 0:
            messages.append(f"{added_count}개 파일 추가됨")
        if duplicate_count > 0:
            messages.append(f"{duplicate_count}개 중복")
        if invalid_count > 0:
            messages.append(f"{invalid_count}개 형식 오류")
        
        if messages:
            self.statusBar().showMessage(" | ".join(messages), 3000)
    
    def remove_selected_template(self):
        """선택된 템플릿 삭제"""
        current_row = self.template_list.currentRow()
        if current_row >= 0:
            self.template_list.takeItem(current_row)
            del self.document_templates[current_row]
            self.statusBar().showMessage("템플릿 삭제됨", 2000)
        else:
            QMessageBox.information(self, "알림", "삭제할 파일을 선택해주세요.")
    
    def clear_all_templates(self):
        """모든 템플릿 삭제"""
        if len(self.document_templates) == 0:
            QMessageBox.information(self, "알림", "삭제할 파일이 없습니다.")
            return
        
        # 확인 다이얼로그
        reply = QMessageBox.question(
            self,
            "전체 삭제 확인",
            f"등록된 {len(self.document_templates)}개의 파일을 모두 삭제하시겠습니까?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            self.template_list.clear()
            self.document_templates.clear()
            self.statusBar().showMessage("모든 템플릿 삭제됨", 2000)
    
    def show_browser(self):
        """브라우저 화면 표시"""
        self.stacked_widget.setCurrentWidget(self.browser_container)
        self.statusBar().showMessage("브라우저 화면")
    
    def show_notice(self):
        """대시보드 화면 표시"""
        self.stacked_widget.setCurrentWidget(self.notice_widget)
        self.statusBar().showMessage("대시보드 화면")
    
    def toggle_browser_submenu(self):
        """브라우저 하위 메뉴 접기/펼치기"""
        self.browser_submenu_visible = not self.browser_submenu_visible
        
        # 하위 버튼들 표시/숨김
        self.kr_draft_btn.setVisible(self.browser_submenu_visible)
        self.overseas_draft_btn.setVisible(self.browser_submenu_visible)
        self.kr_oa_btn.setVisible(self.browser_submenu_visible)
        self.overseas_oa_btn.setVisible(self.browser_submenu_visible)
        self.registration_report_btn.setVisible(self.browser_submenu_visible)
        self.overseas_letter_btn.setVisible(self.browser_submenu_visible)
        
        # 접기/펼치기 버튼 텍스트 변경 (▼/▶)
        if self.browser_submenu_visible:
            self.toggle_btn.setText("▼")
        else:
            self.toggle_btn.setText("▶")
    
    def open_browser_url(self, category):
        """브라우저 화면으로 전환하고 특정 URL 열기"""
        # 브라우저 화면으로 전환
        self.stacked_widget.setCurrentWidget(self.browser_container)
        
        # URL 매핑
        url_map = {
            "국문 초안": "https://kwangandjang.com/knjpms/pages/index.php",
            "해외 초안": "https://kwangandjang.com/knjpms/pages/index.php",
            "국내 OA": "https://kwangandjang.com/knjpms/pages/index.php",
            "해외 OA": "https://kwangandjang.com/knjpms/pages/index.php",
            "등록 결정 보고서": "https://kwangandjang.com/knjpms/pages/index.php",
            "해외 레터": "https://kwangandjang.com/knjpms/pages/index.php",
            "보일러 플레이트": "https://kwangandjang.com/knjpms/pages/index.php"
        }
        
        # 현재 활성 탭의 브라우저로 이동
        if self.tab_widget.count() > 0:
            current_widget = self.tab_widget.currentWidget()
            if isinstance(current_widget, BrowserWidget):
                url = url_map.get(category, "https://kwangandjang.com/knjpms/pages/index.php")
                current_widget.browser.setUrl(QUrl(url))
                self.statusBar().showMessage(f"{category} 페이지로 이동")
        else:
            # 탭이 없으면 새로 생성
            self.add_browser_tab()
    
    def start_overseas_letter_crawling(self):
        """해외 레터 크롤링 시작"""
        print("🔍 [DEBUG] start_overseas_letter_crawling 메서드 호출됨")
        
        # 현재 활성 브라우저 탭 가져오기
        current_widget = self.tab_widget.currentWidget()
        print(f"🔍 [DEBUG] 현재 위젯: {type(current_widget)}")
        
        if not isinstance(current_widget, BrowserWidget):
            print("❌ [DEBUG] BrowserWidget이 아님")
            QMessageBox.warning(
                self,
                "⚠️ 브라우저 없음",
                "먼저 브라우저 탭을 열어주세요."
            )
            return
        
        print("✅ [DEBUG] BrowserWidget 확인 완료, 크롤링 시작")
        
        # 크롤링 진행 다이얼로그 (모달이 아닌 방식으로)
        progress_dialog = CrawlingDialog(self)
        progress_dialog.show()
        
        print("✅ [DEBUG] CrawlingDialog 생성 완료")
        
        # 메인 스레드에서 직접 JavaScript 실행
        self.current_browser = current_widget
        self.current_progress_dialog = progress_dialog
        self.retry_count = 0  # 재시도 카운터 초기화
        self.max_retries = 10  # 최대 재시도 횟수
        
        # JavaScript 실행
        self.execute_crawling_javascript()
    
    def execute_crawling_javascript(self):
        """메인 스레드에서 JavaScript 실행 - 1차 크롤링"""
        print("📤 [DEBUG] JavaScript 실행 시작 (1차 크롤링)")
        
        js_code = """
        (function() {
            var data = {};
            
            console.log("1차 크롤링 JavaScript 시작");
            
            // data-field 속성으로 데이터 추출
            function getDataField(fieldName) {
                var element = document.querySelector('[data-field="' + fieldName + '"]');
                if (element) {
                    var value = element.value || element.textContent || element.innerText || '';
                    console.log("필드 " + fieldName + " = " + value);
                    return value;
                }
                console.log("필드 " + fieldName + " 없음");
                return '';
            }
            
            // data-value 속성에서 값 추출
            function getDataValue(fieldName) {
                var element = document.querySelector('[data-field="' + fieldName + '"]');
                if (element && element.hasAttribute('data-value')) {
                    var value = element.getAttribute('data-value');
                    console.log("필드 " + fieldName + " data-value = " + value);
                    return value;
                }
                console.log("필드 " + fieldName + " data-value 없음");
                return '';
            }
            
            // OURREF - span#m_ref의 텍스트 직접 추출
            var ourrefElement = document.querySelector('#m_ref');
            var ourref = '';
            if (ourrefElement) {
                ourref = ourrefElement.textContent || ourrefElement.innerText || '';
                ourref = ourref.trim();
            }
            console.log("OURREF 추출: '" + ourref + "'");
            data.OURREF = ourref;
            
            // COUNTRY - OURREF 값의 뒤에서 3번째부터 2번째까지 문자
            if (ourref && ourref.length >= 3) {
                var countryCode = ourref.substring(ourref.length - 3, ourref.length - 1);
                console.log("COUNTRY 추출: '" + countryCode + "'");
                data.COUNTRY = countryCode;
            } else {
                data.COUNTRY = '';
            }
            
            // F_ASSOCIATE
            data.F_ASSOCIATE = getDataField('sent_date_type');
            
            // OGAPPNUM
            data.OGAPPNUM = getDataField('officeref_json_apn');
            
            // YOURREF
            data.YOURREF = getDataField('yourref');
            
            // CLIENTREF
            data.CLIENTREF = getDataField('appref');
            
            // GRADE
            data.GRADE = getDataField('app_rating');
            
            // IPMANAGERINFO
            data.IPMANAGERINFO = getDataValue('paid_date_tz');
            
            console.log("1차 크롤링 완료:", data);
            return JSON.stringify(data);
        })();
        """
        
        # JavaScript 실행
        self.current_progress_dialog.update_status("1차 크롤링: 웹페이지에서 데이터 추출 중...")
        self.current_browser.browser.page().runJavaScript(js_code, self.on_javascript_finished)
        print("📤 [DEBUG] runJavaScript 호출 완료 (1차 크롤링)")
    
    def extract_letter_detail_data(self):
        """2차 크롤링: pills-his 탭에서 상세 데이터 추출"""
        print("📤 [DEBUG] 2차 크롤링 시작")
        
        js_code = """
        (function() {
            var result = {
                status: 'SUCCESS',
                latest_date: '',
                latest_date_11: '',
                latest_date_22: '',
                latest_date_33: '',
                OADUEDATE: '',
                report_date: '',
                opinion_date: '',
                RECENT_DATE: '',
                OATYPE: '',
                CONTENT: '',
                DEFAULT_COMMENT: ''
            };
            
            console.log("2차 크롤링: pills-his 탭 데이터 추출 시작");
            
            try {
                // pills-his 탭의 테이블 찾기
                var pillsHisDiv = document.querySelector('div.tab-pane.fade.in.active#pills-his');
                if (!pillsHisDiv) {
                    console.log("pills-his 탭을 찾을 수 없음");
                    result.status = 'ERROR';
                    result.error = 'pills-his tab not found';
                    return JSON.stringify(result);
                }
                
                var table = pillsHisDiv.querySelector('table');
                if (!table) {
                    console.log("테이블을 찾을 수 없음");
                    result.status = 'ERROR';
                    result.error = 'table not found';
                    return JSON.stringify(result);
                }
                
                var rows = table.querySelectorAll('tr');
                console.log("테이블 행 수: " + rows.length);
                
                var dates = [];
                
                // 각 행을 순회하며 날짜 추출
                for (var i = 0; i < rows.length; i++) {
                    var cells = rows[i].querySelectorAll('td, th');
                    
                    for (var j = 0; j < cells.length; j++) {
                        var cellText = (cells[j].innerText || cells[j].textContent || '').trim();
                        var dateObj = new Date(cellText);
                        
                        if (!isNaN(dateObj.getTime())) {
                            dates.push({
                                text: cellText,
                                date: dateObj,
                                row: rows[i],
                                columnIndex: j + 1
                            });
                            console.log("날짜 발견: " + cellText + " (행: " + i + ", 열: " + j + ")");
                        }
                    }
                }
                
                if (dates.length === 0) {
                    console.log("날짜를 찾을 수 없음");
                    result.status = 'ERROR';
                    result.error = 'no dates found';
                    return JSON.stringify(result);
                }
                
                // 가장 최근 날짜 찾기
                dates.sort(function(a, b) { return b.date - a.date; });
                var latestDateInfo = dates[0];
                result.latest_date = latestDateInfo.text;
                console.log("최근 날짜: " + result.latest_date);
                
                // 해당 행의 1열, 2열, 3열 데이터 추출
                var latestRow = latestDateInfo.row;
                var latestCells = latestRow.querySelectorAll('td, th');
                
                // 1열 추출
                if (latestCells.length > 0) {
                    result.latest_date_11 = (latestCells[0].innerText || latestCells[0].textContent || '').trim();
                    console.log("latest_date_11 (1열): " + result.latest_date_11);
                    
                    // OATYPE 결정 로직
                    var latest11Lower = result.latest_date_11.toLowerCase();
                    
                    if (latest11Lower.indexOf('pesr') !== -1) {
                        result.OATYPE = 'PESR';
                        console.log("OATYPE: PESR (latest_date_11에 'pesr' 포함)");
                    } else if (latest11Lower.indexOf('eesr') !== -1) {
                        result.OATYPE = 'EESR';
                        console.log("OATYPE: EESR (latest_date_11에 'eesr' 포함)");
                    } else if (latest11Lower.indexOf('oral') !== -1) {
                        result.OATYPE = 'Oral Proceedings';
                        console.log("OATYPE: Oral Proceedings (latest_date_11에 'oral' 포함)");
                    } else if (latest11Lower.indexOf('hearing') !== -1) {
                        result.OATYPE = 'Hearing Notice';
                        console.log("OATYPE: Hearing Notice (latest_date_11에 'hearing' 포함)");
                    } else if (result.latest_date_11.indexOf('거절') !== -1) {
                        result.OATYPE = 'Decision of Rejection';
                        console.log("OATYPE: Decision of Rejection (latest_date_11에 '거절' 포함)");
                    } else if (result.latest_date_11.indexOf('한정') !== -1) {
                        result.OATYPE = 'Restriction Requirement';
                        console.log("OATYPE: Restriction Requirement (latest_date_11에 '한정' 포함)");
                    } else if (latest11Lower.indexOf('foa') !== -1 || latest11Lower.indexOf('final') !== -1) {
                        result.OATYPE = 'Final Office Action';
                        console.log("OATYPE: Final Office Action (latest_date_11에 'foa' 또는 'final' 포함)");
                    } else {
                        result.OATYPE = 'Office Action';
                        console.log("OATYPE: Office Action (기본값)");
                    }
                }
                
                if (latestCells.length > 1) {
                    result.latest_date_22 = (latestCells[1].innerText || latestCells[1].textContent || '').trim();
                    console.log("latest_date_22 (2열): " + result.latest_date_22);
                }
                
                if (latestCells.length > 2) {
                    result.latest_date_33 = (latestCells[2].innerText || latestCells[2].textContent || '').trim();
                    console.log("latest_date_33 (3열): " + result.latest_date_33);
                }
                
                // OADUEDATE 생성 (날짜 포맷 변경: 2025-03-01 -> March 1, 2025)
                var dateObj = new Date(result.latest_date);
                if (!isNaN(dateObj.getTime())) {
                    var months = ['January', 'February', 'March', 'April', 'May', 'June', 
                                  'July', 'August', 'September', 'October', 'November', 'December'];
                    result.OADUEDATE = months[dateObj.getMonth()] + ' ' + dateObj.getDate() + ', ' + dateObj.getFullYear();
                    console.log("OADUEDATE: " + result.OADUEDATE);
                }
                
                // #his_oa_tb 테이블 확인
                var hisOaTb = document.getElementById('his_oa_tb');
                
                if (!hisOaTb || !hisOaTb.offsetParent) {
                    // 테이블이 없거나 보이지 않으면 클릭 필요
                    console.log("his_oa_tb가 없음, 첫 번째 셀 클릭 시도");
                    if (latestCells[0]) {
                        latestCells[0].click();
                        result.status = 'CLICK_NEEDED';
                        console.log("클릭 실행됨, 재호출 필요");
                        return JSON.stringify(result);
                    }
                }
                
                // his_oa_tb 테이블에서 데이터 추출
                if (hisOaTb && hisOaTb.offsetParent) {
                    console.log("his_oa_tb 테이블 발견, 데이터 추출 시작");
                    
                    var detailRows = hisOaTb.querySelectorAll('tr');
                    console.log("his_oa_tb 행 수: " + detailRows.length);
                    
                    // 2행 3열: report_date
                    if (detailRows.length > 1) {
                        var row2Cells = detailRows[1].querySelectorAll('td, th');
                        if (row2Cells.length > 2) {
                            var reportDateInput = row2Cells[2].querySelector('input[type="date"][data-old]');
                            if (reportDateInput) {
                                result.report_date = reportDateInput.value || reportDateInput.getAttribute('data-old') || '';
                                console.log("report_date (2행 3열): " + result.report_date);
                            }
                        }
                    }
                    
                    // 8행 3열: opinion_date (수정: 9행 -> 8행)
                    if (detailRows.length > 7) {
                        var row8Cells = detailRows[7].querySelectorAll('td, th');
                        if (row8Cells.length > 2) {
                            var opinionDateInput = row8Cells[2].querySelector('input[type="date"][data-old]');
                            if (opinionDateInput) {
                                result.opinion_date = opinionDateInput.value || opinionDateInput.getAttribute('data-old') || '';
                                console.log("opinion_date (8행 3열): " + result.opinion_date);
                            }
                        }
                    }
                    
                    // RECENT_DATE: report_date와 opinion_date 중 더 늦은 날짜
                    if (result.report_date || result.opinion_date) {
                        var reportDate = new Date(result.report_date);
                        var opinionDate = new Date(result.opinion_date);
                        
                        var recentDate = null;
                        var isReportDate = false;
                        var isOpinionDate = false;
                        
                        if (!isNaN(reportDate.getTime()) && !isNaN(opinionDate.getTime())) {
                            if (reportDate > opinionDate) {
                                recentDate = reportDate;
                                isReportDate = true;
                            } else {
                                recentDate = opinionDate;
                                isOpinionDate = true;
                            }
                        } else if (!isNaN(reportDate.getTime())) {
                            recentDate = reportDate;
                            isReportDate = true;
                        } else if (!isNaN(opinionDate.getTime())) {
                            recentDate = opinionDate;
                            isOpinionDate = true;
                        }
                        
                        if (recentDate) {
                            var months = ['January', 'February', 'March', 'April', 'May', 'June', 
                                          'July', 'August', 'September', 'October', 'November', 'December'];
                            result.RECENT_DATE = months[recentDate.getMonth()] + ' ' + recentDate.getDate() + ', ' + recentDate.getFullYear();
                            console.log("RECENT_DATE: " + result.RECENT_DATE);
                            
                            // DEFAULT_COMMENT 설정
                            if (isOpinionDate) {
                                result.DEFAULT_COMMENT = "including your detailed comment regarding";
                                console.log("DEFAULT_COMMENT: opinion_date와 일치 -> " + result.DEFAULT_COMMENT);
                            } else if (isReportDate) {
                                result.DEFAULT_COMMENT = "including a copy of";
                                console.log("DEFAULT_COMMENT: report_date와 일치 -> " + result.DEFAULT_COMMENT);
                            }
                        }
                    }
                }
                
            } catch (e) {
                console.error("2차 크롤링 오류:", e);
                result.status = 'ERROR';
                result.error = e.toString();
            }
            
            console.log("2차 크롤링 완료:", result);
            return JSON.stringify(result);
        })();
        """
        
        # JavaScript 실행
        self.current_progress_dialog.update_status("2차 크롤링: 히스토리 데이터 추출 중...")
        self.current_browser.browser.page().runJavaScript(js_code, self.on_second_crawling_finished)
        print("📤 [DEBUG] 2차 크롤링 JavaScript 실행 완료")
    
    def on_javascript_finished(self, result):
        """JavaScript 실행 완료 콜백 (1차 크롤링)"""
        try:
            import json
            print(f"📥 [DEBUG] 1차 크롤링 결과 수신")
            print(f"📥 [DEBUG] 결과 타입: {type(result)}")
            
            if result is None:
                print("⚠️ [DEBUG] JavaScript 결과가 None입니다")
                self.crawled_data = {}
            else:
                self.crawled_data = json.loads(result) if result else {}
                print(f"✅ [DEBUG] JSON 파싱 완료: {list(self.crawled_data.keys())}")
            
            # Google Sheets에서 추가 데이터 조회
            self.current_progress_dialog.update_status("Google Sheets에서 주소 정보 조회 중...")
            self.fetch_address_data(self.crawled_data)
            print("✅ [DEBUG] fetch_address_data() 완료")
            
            self.current_progress_dialog.update_status("Google Sheets에서 매니저 정보 조회 중...")
            self.fetch_manager_data(self.crawled_data)
            print("✅ [DEBUG] fetch_manager_data() 완료")
            
            # 2차 크롤링 시작
            print("🔄 [DEBUG] 2차 크롤링 시작")
            self.current_progress_dialog.update_status("2차 크롤링: 히스토리 데이터 추출 중...")
            self.extract_letter_detail_data()
            
        except Exception as e:
            print(f"❌ [DEBUG] 1차 크롤링 콜백 오류: {e}")
            import traceback
            traceback.print_exc()
            self.current_progress_dialog.close()
            QMessageBox.critical(self, "❌ 크롤링 오류", f"데이터 처리 중 오류: {str(e)}")
    
    def on_second_crawling_finished(self, result):
        """2차 크롤링 완료 콜백"""
        try:
            import json
            print(f"📥 [DEBUG] 2차 크롤링 결과 수신")
            
            if result is None:
                print("⚠️ [DEBUG] 2차 크롤링 결과가 None입니다")
                second_data = {}
            else:
                second_data = json.loads(result) if result else {}
                print(f"✅ [DEBUG] 2차 크롤링 데이터: {second_data}")
            
            status = second_data.get('status', 'ERROR')
            
            if status == 'CLICK_NEEDED':
                self.retry_count += 1
                print(f"🖱️ [DEBUG] 클릭 필요, 0.5초 후 재시도 (시도 {self.retry_count}/{self.max_retries})")
                
                # 최대 재시도 횟수 확인
                if self.retry_count >= self.max_retries:
                    print(f"❌ [DEBUG] 최대 재시도 횟수 ({self.max_retries}회) 초과")
                    self.current_progress_dialog.close()
                    QMessageBox.information(
                        self,
                        "ℹ️ 레터 작성 불가",
                        f"히스토리 테이블을 찾을 수 없습니다.\n\n이 건은 레터 작성 대상이 아닙니다.\n(재시도 {self.max_retries}회 실패)"
                    )
                    self.statusBar().showMessage("레터 작성 대상 건이 아님")
                    return
                
                # 0.5초 후 재호출
                QTimer.singleShot(500, self.extract_letter_detail_data)
                return
            
            elif status == 'ERROR':
                error_msg = second_data.get('error', 'Unknown error')
                print(f"⚠️ [DEBUG] 2차 크롤링 오류: {error_msg}")
                # 오류가 있어도 1차 데이터로 진행
            
            elif status == 'SUCCESS':
                # 2차 크롤링 데이터를 1차 데이터에 병합
                self.crawled_data['latest_date'] = second_data.get('latest_date', '')
                self.crawled_data['latest_date_11'] = second_data.get('latest_date_11', '')
                self.crawled_data['latest_date_22'] = second_data.get('latest_date_22', '')
                self.crawled_data['latest_date_33'] = second_data.get('latest_date_33', '')
                self.crawled_data['OADUEDATE'] = second_data.get('OADUEDATE', '')
                self.crawled_data['report_date'] = second_data.get('report_date', '')
                self.crawled_data['opinion_date'] = second_data.get('opinion_date', '')
                self.crawled_data['RECENT_DATE'] = second_data.get('RECENT_DATE', '')
                self.crawled_data['OATYPE'] = second_data.get('OATYPE', '')
                self.crawled_data['CONTENT'] = second_data.get('CONTENT', '')
                self.crawled_data['DEFAULT_COMMENT'] = second_data.get('DEFAULT_COMMENT', '')
                
                print(f"✅ [DEBUG] 2차 크롤링 데이터 병합 완료")
            
            # 크롤링 완료
            self.current_progress_dialog.update_status("크롤링 완료!")
            print(f"🎉 [DEBUG] 전체 크롤링 완료")
            print(f"🎉 [DEBUG] 최종 데이터: {self.crawled_data}")
            
            # 다이얼로그 닫기
            self.current_progress_dialog.close()
            
            # 결과 처리
            self.process_crawling_result(self.crawled_data)
            
        except Exception as e:
            print(f"❌ [DEBUG] 2차 크롤링 콜백 오류: {e}")
            import traceback
            traceback.print_exc()
            self.current_progress_dialog.close()
            QMessageBox.critical(self, "❌ 크롤링 오류", f"2차 크롤링 중 오류: {str(e)}")
    
    def fetch_address_data(self, crawled_data):
        """Google Sheets에서 주소 데이터 조회 - 부분 매칭 방식"""
        try:
            f_associate = crawled_data.get('F_ASSOCIATE', '')
            if not f_associate:
                return
            
            ADDRESS_CSV_URL = 'https://docs.google.com/spreadsheets/d/e/2PACX-1vQIlFrHKg51ZYjO4Xb8MyRxjD3ydD_jcWg6aEko5PcuMsF9sNHJ0fgkb8WnQPYhTN_wcBSLqd9ejJby/pub?gid=0&single=true&output=csv'
            
            # CSV 다운로드 및 파싱
            response = urllib.request.urlopen(ADDRESS_CSV_URL)
            content = response.read().decode('utf-8')
            csv_reader = csv.DictReader(content.splitlines())
            
            # 부분 매칭으로 주소 찾기
            target = f_associate.lower()
            for row in csv_reader:
                # 'associate' 컬럼 값 찾기
                assoc_val = next((row[k] for k in row.keys() if k.lower() == 'associate'), None)
                if not assoc_val:
                    continue
                
                # 부분 매칭 확인
                if target in assoc_val.lower() or assoc_val.lower() in target:
                    crawled_data['FOREIGN_ASSOCIATE'] = assoc_val
                    
                    # ADDRESS1-4 추출
                    for key, value in row.items():
                        key_lower = key.lower().replace(' ', '')
                        if key_lower == 'address1':
                            crawled_data['ADDRESS1'] = value
                        elif key_lower == 'address2':
                            crawled_data['ADDRESS2'] = value
                        elif key_lower == 'address3':
                            crawled_data['ADDRESS3'] = value
                        elif key_lower == 'address4':
                            crawled_data['ADDRESS4'] = value
                    return
            
            # 매칭 실패 시 빈 값 설정
            crawled_data['FOREIGN_ASSOCIATE'] = f_associate
            crawled_data['ADDRESS1'] = ''
            crawled_data['ADDRESS2'] = ''
            crawled_data['ADDRESS3'] = ''
            crawled_data['ADDRESS4'] = ''
                    
        except Exception as e:
            print(f"주소 데이터 조회 오류: {e}")
            crawled_data['FOREIGN_ASSOCIATE'] = crawled_data.get('F_ASSOCIATE', '')
            crawled_data['ADDRESS1'] = ''
            crawled_data['ADDRESS2'] = ''
            crawled_data['ADDRESS3'] = ''
            crawled_data['ADDRESS4'] = ''
    
    def fetch_manager_data(self, crawled_data):
        """Google Sheets에서 매니저 데이터 조회 - 1열 매칭, 2열/6열 추출"""
        try:
            ipmanagerinfo = crawled_data.get('IPMANAGERINFO', '')
            if not ipmanagerinfo:
                print("⚠️ [DEBUG] IPMANAGERINFO가 비어있음")
                return
            
            print(f"🔍 [DEBUG] IPMANAGERINFO 검색: '{ipmanagerinfo}'")
            
            MANAGER_CSV_URL = 'https://docs.google.com/spreadsheets/d/e/2PACX-1vQIlFrHKg51ZYjO4Xb8MyRxjD3ydD_jcWg6aEko5PcuMsF9sNHJ0fgkb8WnQPYhTN_wcBSLqd9ejJby/pub?gid=721799577&single=true&output=csv'
            
            # CSV 다운로드 및 파싱
            response = urllib.request.urlopen(MANAGER_CSV_URL)
            content = response.read().decode('utf-8')
            
            # CSV를 리스트로 읽기 (헤더 없이)
            csv_reader = csv.reader(content.splitlines())
            rows = list(csv_reader)
            
            if not rows:
                print("⚠️ [DEBUG] CSV가 비어있음")
                return
            
            print(f"📊 [DEBUG] CSV 총 행 수: {len(rows)}")
            if len(rows) > 0:
                print(f"📊 [DEBUG] CSV 첫 행 (헤더): {rows[0]}")
            
            # 각 행을 순회하며 1열(인덱스 0)과 매칭
            # 첫 행이 헤더인 경우를 고려하여 1번 인덱스부터 시작
            start_idx = 1 if len(rows) > 1 else 0
            
            for idx in range(start_idx, len(rows)):
                row = rows[idx]
                
                # 행이 비어있거나 컬럼이 부족한 경우 스킵
                if not row or len(row) < 1:
                    continue
                
                # 1열(인덱스 0) 값 가져오기
                col1_value = row[0].strip() if row[0] else ''
                
                # 매칭 확인 (완전 일치)
                if col1_value == ipmanagerinfo:
                    print(f"✅ [DEBUG] 매칭 발견 (행 {idx}): 1열='{col1_value}'")
                    
                    # 2열(인덱스 1): CASE_MANAGER
                    if len(row) > 1:
                        crawled_data['CASE_MANAGER'] = row[1].strip() if row[1] else ''
                    else:
                        crawled_data['CASE_MANAGER'] = ''
                    
                    # 6열(인덱스 5): MANAGER_EMAIL
                    if len(row) > 5:
                        crawled_data['MANAGER_EMAIL'] = row[5].strip() if row[5] else ''
                    else:
                        crawled_data['MANAGER_EMAIL'] = ''
                    
                    print(f"📦 [DEBUG] 추출된 매니저 정보:")
                    print(f"  CASE_MANAGER (2열): {crawled_data.get('CASE_MANAGER', '')}")
                    print(f"  MANAGER_EMAIL (6열): {crawled_data.get('MANAGER_EMAIL', '')}")
                    
                    # 첫 번째 매칭만 사용
                    return
            
            # 매칭되는 행이 없는 경우
            print(f"⚠️ [DEBUG] 매칭되는 행을 찾지 못함: '{ipmanagerinfo}'")
            print(f"⚠️ [DEBUG] CSV 1열 값들 샘플 (최대 5개):")
            for idx in range(start_idx, min(start_idx + 5, len(rows))):
                if rows[idx]:
                    print(f"  행 {idx}: '{rows[idx][0] if rows[idx] else ''}'")
            
            crawled_data['CASE_MANAGER'] = ''
            crawled_data['MANAGER_EMAIL'] = ''
            
        except Exception as e:
            print(f"❌ [DEBUG] 매니저 데이터 조회 오류: {e}")
            import traceback
            traceback.print_exc()
            crawled_data['CASE_MANAGER'] = ''
            crawled_data['MANAGER_EMAIL'] = ''
    
    def process_crawling_result(self, crawled_data):
        """크롤링 결과 처리"""
        print("🎉 [DEBUG] process_crawling_result 호출")
        print(f"📊 [DEBUG] 크롤링 데이터: {crawled_data}")
        
        # CLIENTREF 확인
        client_ref = crawled_data.get('CLIENTREF', '')
        print(f"🔍 [DEBUG] CLIENTREF: '{client_ref}'")
        
        if not client_ref:
            print("⚠️ [DEBUG] CLIENTREF가 비어있음")
            QMessageBox.warning(
                self,
                "⚠️ 데이터 없음",
                "CLIENTREF 정보를 찾을 수 없습니다.\n웹페이지 구조를 확인해주세요."
            )
            return
        
        # 해외 사건 여부 확인 (CLIENTREF에 "KR" 포함되어 있으면 국내 사건)
        if "KR" in client_ref.upper():
            print(f"🇰🇷 [DEBUG] 국내 사건 감지: '{client_ref}'")
            QMessageBox.warning(
                self,
                "⚠️ 국내 사건",
                f"이것은 국내 사건입니다.\n\nCLIENTREF: {client_ref}\n\n해외 레터는 해외 사건에서만 사용할 수 있습니다."
            )
            return
        
        # 해외 사건인 경우: 사용자 질문 다이얼로그 표시
        print("📋 [DEBUG] 사용자 질문 다이얼로그 표시")
        question_dialog = UserQuestionDialog(self)
        
        if question_dialog.exec() == QDialog.Accepted:
            # 사용자가 확인을 누른 경우
            answer_type = question_dialog.get_answer_type()
            crawled_data['CONTENT'] = answer_type
            print(f"✅ [DEBUG] CONTENT(answer_type) 설정: {answer_type}")
            
            # 결과 표시
            print("🌏 [DEBUG] 해외 사건 확인, 결과 팝업 표시")
            self.statusBar().showMessage("해외 사건 확인 완료 - 크롤링 결과 표시")
            result_dialog = ResultDialog(crawled_data, self)
            print("✅ [DEBUG] ResultDialog 생성 완료, exec() 호출")
            result_dialog.exec()
        else:
            # 사용자가 취소를 누른 경우
            print("❌ [DEBUG] 사용자가 질문 다이얼로그를 취소함")
            self.statusBar().showMessage("레터 작성이 취소되었습니다")
    
    def on_crawling_finished(self, crawled_data, progress_dialog):
        """크롤링 완료 처리"""
        print("🎉 [DEBUG] on_crawling_finished 호출됨")
        print(f"📊 [DEBUG] 크롤링 데이터: {crawled_data}")
        
        progress_dialog.close()
        
        # CLIENTREF 확인
        client_ref = crawled_data.get('CLIENTREF', '')
        print(f"🔍 [DEBUG] CLIENTREF: '{client_ref}'")
        
        if not client_ref:
            print("⚠️ [DEBUG] CLIENTREF가 비어있음")
            QMessageBox.warning(
                self,
                "⚠️ 데이터 없음",
                "CLIENTREF 정보를 찾을 수 없습니다.\n웹페이지 구조를 확인해주세요."
            )
            return
        
        # 해외 사건 여부 확인 (CLIENTREF에 "KR" 포함되어 있으면 국내 사건)
        if "KR" in client_ref.upper():
            print(f"🇰🇷 [DEBUG] 국내 사건 감지: '{client_ref}'")
            QMessageBox.warning(
                self,
                "⚠️ 국내 사건",
                f"이것은 국내 사건입니다.\n\nCLIENTREF: {client_ref}\n\n해외 레터는 해외 사건에서만 사용할 수 있습니다."
            )
            return
        
        # 해외 사건인 경우 결과 표시
        print("🌏 [DEBUG] 해외 사건 확인, 결과 팝업 표시")
        self.statusBar().showMessage("해외 사건 확인 완료 - 크롤링 결과 표시")
        result_dialog = ResultDialog(crawled_data, self)
        print("✅ [DEBUG] ResultDialog 생성 완료, exec() 호출")
        result_dialog.exec()
    
    def on_crawling_error(self, error_message, progress_dialog):
        """크롤링 에러 처리"""
        progress_dialog.close()
        QMessageBox.critical(
            self,
            "❌ 크롤링 오류",
            error_message
        )
        self.statusBar().showMessage("크롤링 오류 발생")
    
    
    def open_settings(self):
        """설정 버튼 클릭 - 비밀번호 확인"""
        from PySide6.QtWidgets import QInputDialog
        
        # 비밀번호 입력 다이얼로그
        password, ok = QInputDialog.getText(
            self, 
            "🔒 설정", 
            "비밀번호를 입력하세요:",
            QLineEdit.EchoMode.Password
        )
        
        if ok:
            if password == "8989":
                # 비밀번호 정확 - 텍스트 편집기 열기
                self.open_text_editor()
            else:
                # 비밀번호 오류
                QMessageBox.warning(
                    self,
                    "❌ 비밀번호 오류",
                    "비밀번호가 올바르지 않습니다."
                )
                self.statusBar().showMessage("비밀번호 오류")
    
    def open_text_editor(self):
        """텍스트 편집기 팝업"""
        from PySide6.QtWidgets import QDialog, QVBoxLayout, QTextEdit, QPushButton, QHBoxLayout
        
        # 다이얼로그 생성
        dialog = QDialog(self)
        dialog.setWindowTitle("⚙️ 사용 방법 텍스트 편집")
        dialog.setMinimumSize(600, 400)
        
        layout = QVBoxLayout()
        
        # 안내 라벨
        info_label = QTextEdit()
        info_label.setReadOnly(True)
        info_label.setMaximumHeight(50)
        info_label.setStyleSheet("background-color: #f0f0f0; border: 1px solid #ddd; border-radius: 5px;")
        info_label.setHtml("""
        <div style='padding: 5px; font-size: 12px;'>
            <strong>📝 안내:</strong> 아래에서 제어창 하단에 표시될 텍스트를 편집하세요. (각 줄이 리스트 항목이 됩니다)
        </div>
        """)
        layout.addWidget(info_label)
        
        # 텍스트 편집기
        text_editor = QTextEdit()
        text_editor.setPlainText(self.settings_text)
        text_editor.setStyleSheet("""
            QTextEdit {
                font-size: 13px;
                line-height: 1.6;
                padding: 10px;
                border: 2px solid #3498db;
                border-radius: 5px;
            }
        """)
        layout.addWidget(text_editor)
        
        # 버튼 레이아웃
        button_layout = QHBoxLayout()
        
        # 저장 버튼
        save_btn = QPushButton("💾 저장")
        save_btn.setMinimumHeight(40)
        save_btn.setStyleSheet("""
            QPushButton {
                background-color: #27ae60;
                color: white;
                border: none;
                border-radius: 5px;
                padding: 10px;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #229954;
            }
        """)
        
        def save_text():
            self.settings_text = text_editor.toPlainText()
            self.update_info_text()
            self.statusBar().showMessage("✅ 사용 방법 텍스트가 업데이트되었습니다")
            dialog.accept()
        
        save_btn.clicked.connect(save_text)
        button_layout.addWidget(save_btn)
        
        # 취소 버튼
        cancel_btn = QPushButton("✖️ 취소")
        cancel_btn.setMinimumHeight(40)
        cancel_btn.setStyleSheet("""
            QPushButton {
                background-color: #95a5a6;
                color: white;
                border: none;
                border-radius: 5px;
                padding: 10px;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #7f8c8d;
            }
        """)
        cancel_btn.clicked.connect(dialog.reject)
        button_layout.addWidget(cancel_btn)
        
        layout.addLayout(button_layout)
        
        dialog.setLayout(layout)
        dialog.exec()
    
    def update_info_text(self):
        """제어창 하단 정보 텍스트 업데이트"""
        # 텍스트를 줄 단위로 분리하여 리스트로 변환
        lines = self.settings_text.strip().split('\n')
        list_items = '\n'.join([f"<li>{line}</li>" for line in lines if line.strip()])
        
        html_content = f"""
        <div style='font-size: 12px;'>
            <p style='margin: 5px 0;'><strong>📌 사용 방법</strong></p>
            <ul style='margin: 5px 0; padding-left: 20px;'>
                {list_items}
            </ul>
            <p style='margin: 8px 0 5px 0; color: #e74c3c; font-weight: bold;'>
                🆕 저장 완료 문구 감지
            </p>
            <p style='margin: 5px 0; font-size: 11px; color: #95a5a6;'>
                "마지막으로 저장됨" 문구 감지 후<br>
                자동으로 탭 닫기
            </p>
        </div>
        """
        
        self.info_widget.setHtml(html_content)
    
    def show_help(self):
        """공지사항 팝업 표시"""
        from PySide6.QtWidgets import QDialog, QVBoxLayout, QTextBrowser, QPushButton
        
        # 커스텀 다이얼로그 생성
        dialog = QDialog(self)
        dialog.setWindowTitle("📢 공지사항")
        dialog.setMinimumSize(600, 500)
        
        layout = QVBoxLayout()
        
        # 텍스트 브라우저 (HTML 지원)
        text_browser = QTextBrowser()
        text_browser.setOpenExternalLinks(False)
        
        help_html = """
        <style>
            body { 
                font-family: 'Malgun Gothic', 'Segoe UI', sans-serif; 
                padding: 15px;
                background-color: #f5f5f5;
            }
            h2 { 
                color: #2c3e50; 
                border-bottom: 2px solid #3498db; 
                padding-bottom: 8px;
                margin-top: 20px;
            }
            h3 { 
                color: #34495e; 
                margin: 15px 0 8px 0; 
            }
            ul { 
                margin: 5px 0; 
                padding-left: 25px; 
            }
            li { 
                margin: 5px 0; 
                line-height: 1.6;
            }
            .highlight { 
                color: #e74c3c; 
                font-weight: bold; 
            }
            .info-box {
                background-color: #fff3cd;
                border-left: 4px solid #ffc107;
                padding: 10px;
                margin: 10px 0;
            }
            .footer {
                text-align: center;
                color: #7f8c8d;
                font-size: 12px;
                margin-top: 20px;
                padding-top: 10px;
                border-top: 1px solid #ddd;
            }
        </style>
        
        <h2>🎯 기본 사용법</h2>
        <ul>
            <li><b>🌐 브라우저 버튼</b>: 웹 브라우저 화면으로 전환</li>
            <li><b>📊 대시보드 버튼</b>: 시스템 정보 확인</li>
            <li><b>제어창 크기 조절</b>: 제어창과 화면창 사이의 경계선을 드래그하여 크기 조절</li>
        </ul>
        
        <h2>🌐 브라우저 기능</h2>
        <h3>네비게이션 버튼</h3>
        <ul>
            <li><b>◀</b> : 뒤로가기</li>
            <li><b>▶</b> : 앞으로가기</li>
            <li><b>🏠</b> : 홈 페이지로 이동</li>
            <li><b>⟳</b> : 현재 페이지 새로고침</li>
            <li><b>➕</b> : 새 탭 추가</li>
        </ul>
        
        <h3>하위 메뉴</h3>
        <ul>
            <li><b>📝 국문 초안</b>: 국내 특허 초안 작성</li>
            <li><b>🌍 해외 초안</b>: 해외 특허 초안 작성</li>
            <li><b>📋 국내 OA</b>: 국내 의견제출서</li>
            <li><b>🌏 해외 OA</b>: 해외 의견제출서</li>
            <li><b>📄 등록 결정 보고서</b>: 등록 결정 보고서 작성</li>
            <li><b>✉️ 해외 레터</b>: 해외 레터 작성</li>
            <li><b>📋 보일러 플레이트</b>: 보일러 플레이트 템플릿</li>
        </ul>
        
        <h2>✨ 특별 기능</h2>
        
        <div class="info-box">
            <h3>🔒 자동 세션 유지</h3>
            <ul>
                <li>로그인 후 프로그램을 재시작해도 세션 유지</li>
                <li>쿠키가 자동으로 저장됨</li>
                <li>LocalStorage 및 SessionStorage 지원</li>
            </ul>
        </div>
        
        <div class="info-box">
            <h3 class="highlight">⚡ 작업 완료 자동 감지</h3>
            <ul>
                <li><b>대상 페이지</b>: p_ltrnew.php</li>
                <li><b>동작</b>: 전송 버튼(btn_confirm) 클릭 시</li>
                <li><b>감지</b>: "마지막으로 저장됨" 문구 자동 감지</li>
                <li><b>결과</b>: 문구가 나타나면 2초 후 탭 자동 닫기</li>
            </ul>
        </div>
        
        <h2>💡 팁</h2>
        <ul>
            <li>제어창과 화면창의 크기는 마음대로 조절할 수 있습니다</li>
            <li>브라우저와 대시보드를 자유롭게 전환하며 사용하세요</li>
            <li>브라우저는 백그라운드에서 계속 실행됩니다</li>
        </ul>
        
        <div class="footer">
            <p><b>Colosseum v2.6.0</b></p>
            <p>Kwang & Jang Intellectual Property Law Firm</p>
        </div>
        """
        
        text_browser.setHtml(help_html)
        layout.addWidget(text_browser)
        
        # 확인 버튼
        ok_button = QPushButton("확인")
        ok_button.setMinimumHeight(40)
        ok_button.clicked.connect(dialog.accept)
        ok_button.setStyleSheet("""
            QPushButton {
                background-color: #3498db;
                color: white;
                border: none;
                border-radius: 5px;
                padding: 10px;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #2980b9;
            }
        """)
        layout.addWidget(ok_button)
        
        dialog.setLayout(layout)
        dialog.exec()
        self.statusBar().showMessage("공지사항 확인")
    
    def add_browser_tab(self):
        """브라우저 탭 추가"""
        browser_widget = BrowserWidget(main_window=self)
        tab_count = self.tab_widget.count()
        index = self.tab_widget.addTab(browser_widget, f"🌐 페이지 {tab_count + 1}")
        self.tab_widget.setCurrentIndex(index)
        self.statusBar().showMessage(f"브라우저 탭 추가됨 (페이지 {tab_count + 1})")
    
    def add_browser_tab_and_return(self):
        """브라우저 탭 추가하고 위젯 반환 (새 창을 탭으로 열 때 사용)"""
        browser_widget = BrowserWidget(main_window=self)
        tab_count = self.tab_widget.count()
        index = self.tab_widget.addTab(browser_widget, f"🌐 페이지 {tab_count + 1}")
        self.tab_widget.setCurrentIndex(index)
        self.statusBar().showMessage(f"새 창이 탭으로 열림 (페이지 {tab_count + 1})")
        return browser_widget
    
    def close_tab(self, index):
        """탭 닫기"""
        if self.tab_widget.count() > 1:  # 최소 1개 탭 유지
            tab_name = self.tab_widget.tabText(index)
            self.tab_widget.removeTab(index)
            self.statusBar().showMessage(f"탭 닫힘: {tab_name}")
        else:
            QMessageBox.warning(
                self,
                "경고",
                "최소 1개의 탭은 유지되어야 합니다."
            )
            self.statusBar().showMessage("최소 1개의 탭은 유지되어야 합니다")


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("멀티 기능 프로그램")
    app.setOrganizationName("KwangAndJang")
    
    # 스타일 설정
    app.setStyle("Fusion")
    
    window = MainWindow()
    window.show()
    
    print("🚀 프로그램 시작 - '마지막으로 저장됨' 문구 감지 자동 닫기 활성화")
    
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
