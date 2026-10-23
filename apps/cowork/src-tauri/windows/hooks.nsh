; RAI Cowork — NSIS installer hooks (spec cowork-windows §Design 3, R-2, R-10; T-9).
;
; The installer never writes the native-messaging manifest or registry keys
; itself: it calls the installed binary, which is the one writer
; (src/native_install.rs). NSIS writes files in the ANSI codepage, which would
; break a Vietnamese install path, and two writers drift.
;
; Exit codes of `cowork.exe --register-native-host` / `--unregister-native-host`:
;   0 ok · 3 needs_machine_registration (policy NativeMessagingUserLevelHosts=0
;   for Chrome or Edge, so the host must go to HKLM, which needs elevation) ·
;   other = named failure on stderr.

; Bridge processes (cowork.exe started by Chrome/Edge with a
; chrome-extension:// origin in argv) hold the exe open, so an update or an
; uninstall could not replace/remove it. They keep no state; the extension
; reconnects (spec G-2). Only processes running OUR installed exe are stopped.
!macro COWORK_STOP_BRIDGES
  nsExec::ExecToLog `powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "Get-CimInstance Win32_Process -Filter \"Name='cowork.exe'\" | Where-Object { $$_.CommandLine -like '*chrome-extension://*' -and $$_.ExecutablePath -eq '$INSTDIR\cowork.exe' } | ForEach-Object { Stop-Process -Id $$_.ProcessId -Force -ErrorAction SilentlyContinue }"`
  Pop $0
!macroend

!macro NSIS_HOOK_PREINSTALL
  ; Also runs on an update (passive updater install).
  !insertmacro COWORK_STOP_BRIDGES
!macroend

!macro NSIS_HOOK_POSTINSTALL
  ExecWait '"$INSTDIR\cowork.exe" --register-native-host' $0
  ${If} $0 == 3
    ; R-10: a policy forces per-machine registration. Interactive install:
    ; ask UAC once and re-run with --machine. Silent install: no prompt — IT
    ; re-runs `cowork.exe --register-native-host --machine` elevated.
    IfSilent cowork_register_check 0
    DetailPrint "RAI Cowork: chính sách trình duyệt yêu cầu đăng ký cho cả máy — cần quyền quản trị."
    ExecShellWait "runas" "$INSTDIR\cowork.exe" "--register-native-host --machine" SW_HIDE
    cowork_register_check:
    ; ExecShellWait returns no exit code: verify by re-running the
    ; non-elevated registration, which succeeds only when the machine scope
    ; is already exactly right.
    ExecWait '"$INSTDIR\cowork.exe" --register-native-host' $0
  ${EndIf}
  ${If} $0 != 0
    SetErrorLevel $0
    IfSilent +2
    MessageBox MB_ICONSTOP|MB_OK "RAI Cowork: không đăng ký được cầu nối tiện ích trình duyệt (mã $0). Chạy lại bộ cài, hoặc nhờ IT chạy: cowork.exe --register-native-host --machine"
    Abort "RAI Cowork: native host registration failed (exit $0)"
  ${EndIf}
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  !insertmacro COWORK_STOP_BRIDGES
  ExecWait '"$INSTDIR\cowork.exe" --unregister-native-host' $0
  ${If} $0 == 3
    ; Per-machine entries (HKLM / %ProgramData%) need elevation to remove.
    IfSilent cowork_unregister_done 0
    ExecShellWait "runas" "$INSTDIR\cowork.exe" "--unregister-native-host --machine" SW_HIDE
    ExecWait '"$INSTDIR\cowork.exe" --unregister-native-host' $0
    cowork_unregister_done:
  ${EndIf}
  ; Never block an uninstall on this: report and go on.
  ${If} $0 != 0
    DetailPrint "RAI Cowork: chưa gỡ hết đăng ký cầu nối (mã $0) — IT chạy: cowork.exe --unregister-native-host --machine"
    SetErrorLevel $0
  ${EndIf}
!macroend
