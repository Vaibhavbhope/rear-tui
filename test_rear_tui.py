import subprocess
import tempfile
import os
import shutil
import pytest

SCRIPT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rear-tui.sh')

@pytest.fixture
def setup_env():
    temp_dir = tempfile.mkdtemp()

    # Mock 'id'
    with open(os.path.join(temp_dir, 'id'), 'w') as f:
        f.write('#!/bin/bash\n')
        f.write('if [ "$1" == "-u" ]; then echo "0"; else /usr/bin/id "$@"; fi\n')
    os.chmod(os.path.join(temp_dir, 'id'), 0o755)

    # Mock 'rear'
    with open(os.path.join(temp_dir, 'rear'), 'w') as f:
        f.write('#!/bin/bash\n')
        f.write(f'echo "$@" >> {os.path.join(temp_dir, "rear_calls.log")}\n')
    os.chmod(os.path.join(temp_dir, 'rear'), 0o755)

    # Mock 'whiptail'
    with open(os.path.join(temp_dir, 'whiptail'), 'w') as f:
        f.write('#!/bin/bash\n')
        f.write(f'echo "$@" >> {os.path.join(temp_dir, "whiptail_calls.log")}\n')
        f.write(f'if [ -f {os.path.join(temp_dir, "whiptail_responses")} ]; then\n')
        f.write(f'    RESP=$(head -n 1 {os.path.join(temp_dir, "whiptail_responses")})\n')
        f.write(f'    sed -i "1d" {os.path.join(temp_dir, "whiptail_responses")}\n')
        f.write('    IFS="|" read -r EXIT_CODE OUTPUT_TEXT <<< "$RESP"\n')
        f.write('    if [ -n "$OUTPUT_TEXT" ]; then echo -n "$OUTPUT_TEXT" >&2; fi\n')
        f.write('    if [ -n "$EXIT_CODE" ]; then exit $EXIT_CODE; fi\n')
        f.write('fi\n')
        f.write('exit 0\n')
    os.chmod(os.path.join(temp_dir, 'whiptail'), 0o755)

    # Use a fake /etc/rear using a wrapper for bash source and setting OUTCONF
    # Actually wait, rear-tui.sh hardcodes OUTCONF="/etc/rear/rear-tui.conf"
    # To avoid changing rear-tui.sh and to not use sudo, we can't easily override OUTCONF
    # unless we use a fake file system or intercept the command.
    # We can inject a sed in the test to rewrite OUTCONF locally or mock bash.
    # Better yet, let's create a temporary modified version of rear-tui.sh for testing!

    test_script_path = os.path.join(temp_dir, 'rear-tui.sh')
    with open(SCRIPT_PATH, 'r') as src, open(test_script_path, 'w') as dst:
        script_content = src.read()
        # Replace hardcoded /etc/rear/rear-tui.conf with a local path
        script_content = script_content.replace('/etc/rear/rear-tui.conf', os.path.join(temp_dir, 'rear-tui.conf'))
        # Replace /etc/rear/cifs
        script_content = script_content.replace('/etc/rear/cifs', os.path.join(temp_dir, 'cifs'))
        dst.write(script_content)

    os.chmod(test_script_path, 0o755)

    env = os.environ.copy()
    env['PATH'] = f"{temp_dir}:{env['PATH']}"
    env['TEST_TEMP_DIR'] = temp_dir
    env['TEST_SCRIPT_PATH'] = test_script_path

    yield env

    shutil.rmtree(temp_dir)

def write_responses(env, responses):
    temp_dir = env['TEST_TEMP_DIR']
    with open(os.path.join(temp_dir, 'whiptail_responses'), 'w') as f:
        for code, text in responses:
            f.write(f"{code}|{text}\n")

def test_main_menu_exit(setup_env):
    write_responses(setup_env, [
        (0, "6") # Select Exit in Main Menu
    ])
    result = subprocess.run(['bash', setup_env['TEST_SCRIPT_PATH']], env=setup_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert result.returncode == 0

    with open(os.path.join(setup_env['TEST_TEMP_DIR'], 'whiptail_calls.log'), 'r') as f:
        calls = f.read()
    assert "Choose an action" in calls

def test_missing_rear(setup_env):
    # Overwrite 'rear' to not exist in PATH
    os.remove(os.path.join(setup_env['TEST_TEMP_DIR'], 'rear'))

    write_responses(setup_env, [
        (0, "") # Just pressing Ok to the "ReaR Missing" box
    ])
    result = subprocess.run(['bash', setup_env['TEST_SCRIPT_PATH']], env=setup_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert result.returncode == 1

    with open(os.path.join(setup_env['TEST_TEMP_DIR'], 'whiptail_calls.log'), 'r') as f:
        calls = f.read()
    assert "ReaR Missing" in calls

def test_missing_root(setup_env):
    # Overwrite 'id' to return 1000
    with open(os.path.join(setup_env['TEST_TEMP_DIR'], 'id'), 'w') as f:
        f.write('#!/bin/bash\n')
        f.write('echo "1000"\n')

    write_responses(setup_env, [
        (0, "") # Ok to "Permissions"
    ])
    result = subprocess.run(['bash', setup_env['TEST_SCRIPT_PATH']], env=setup_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert result.returncode == 1

    with open(os.path.join(setup_env['TEST_TEMP_DIR'], 'whiptail_calls.log'), 'r') as f:
        calls = f.read()
    assert "Permissions" in calls

def test_create_rescue_media_and_backup(setup_env):
    write_responses(setup_env, [
        (0, "1"), # Main menu: 1
        (0, ""),  # Confirm Yes
        (0, "6")  # Main menu: Exit
    ])
    result = subprocess.run(['bash', setup_env['TEST_SCRIPT_PATH']], env=setup_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert result.returncode == 0

    with open(os.path.join(setup_env['TEST_TEMP_DIR'], 'rear_calls.log'), 'r') as f:
        calls = f.read()
    assert "mkbackup" in calls

def test_create_only_backup(setup_env):
    write_responses(setup_env, [
        (0, "2"), # Main menu: 2
        (0, ""),  # Confirm Yes
        (0, "6")  # Main menu: Exit
    ])
    result = subprocess.run(['bash', setup_env['TEST_SCRIPT_PATH']], env=setup_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert result.returncode == 0

    with open(os.path.join(setup_env['TEST_TEMP_DIR'], 'rear_calls.log'), 'r') as f:
        calls = f.read()
    assert "mkbackuponly" in calls

def test_create_rescue_media_only(setup_env):
    write_responses(setup_env, [
        (0, "3"), # Main menu: 3
        (0, ""),  # Confirm Yes
        (0, "6")  # Main menu: Exit
    ])
    result = subprocess.run(['bash', setup_env['TEST_SCRIPT_PATH']], env=setup_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert result.returncode == 0

    with open(os.path.join(setup_env['TEST_TEMP_DIR'], 'rear_calls.log'), 'r') as f:
        calls = f.read()
    assert "mkrescue" in calls

def test_edit_configuration_output(setup_env):
    write_responses(setup_env, [
        (0, "4"), # Main menu: Edit Configuration
        (0, "1"), # Edit config: Configure OUTPUT
        (0, "ISO"), # Output type
        (0, "file://"), # Output URL base
        (0, "/mnt/backup"), # Output URL
        (0, ""), # Msgbox saved
        (0, "8"), # Edit config: Save and Return
        (0, ""), # Msgbox config saved
        (0, "6")  # Main menu: Exit
    ])
    result = subprocess.run(['bash', setup_env['TEST_SCRIPT_PATH']], env=setup_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert result.returncode == 0

    with open(os.path.join(setup_env['TEST_TEMP_DIR'], 'rear-tui.conf'), 'r') as f:
        config = f.read()
    assert "OUTPUT=ISO" in config
    assert "OUTPUT_URL=/mnt/backup" in config

def test_config_backup(setup_env):
    write_responses(setup_env, [
        (0, "4"), # Edit Configuration
        (0, "2"), # Configure Backup
        (0, "NETFS"), # Backup type
        (0, "nfs://"), # Backup URL base
        (0, "nfs://server/path"), # Backup URL
        (0, ""), # Msgbox saved
        (0, "8"), # Edit config: Save and Return
        (0, ""), # Msgbox config saved
        (0, "6")  # Main menu: Exit
    ])
    result = subprocess.run(['bash', setup_env['TEST_SCRIPT_PATH']], env=setup_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert result.returncode == 0

    with open(os.path.join(setup_env['TEST_TEMP_DIR'], 'rear-tui.conf'), 'r') as f:
        config = f.read()
    assert "BACKUP=NETFS" in config
    assert "BACKUP_URL=nfs://server/path" in config

def test_config_vg(setup_env):
    write_responses(setup_env, [
        (0, "4"), # Edit Configuration
        (0, "3"), # Configure VG
        (0, "vg00"), # VG input
        (0, ""), # Msgbox saved
        (0, "8"), # Edit config: Save and Return
        (0, ""), # Msgbox config saved
        (0, "6")  # Main menu: Exit
    ])
    result = subprocess.run(['bash', setup_env['TEST_SCRIPT_PATH']], env=setup_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert result.returncode == 0

    with open(os.path.join(setup_env['TEST_TEMP_DIR'], 'rear-tui.conf'), 'r') as f:
        config = f.read()
    assert "VG=vg00" in config

def test_config_networking_multipath(setup_env):
    write_responses(setup_env, [
        (0, "4"), # Edit Configuration
        (0, "5"), # Configure Networking
        (0, "YES"), # Use static networking
        (0, ""), # Msgbox config saved
        (0, "6"), # Configure Multipath
        (0, "AUTOEXCLUDE_MULTIPATH=y"), # Multipath option
        (0, ""), # Msgbox config saved
        (0, "8"), # Save and Return
        (0, ""), # Msgbox config saved
        (0, "6") # Exit
    ])
    result = subprocess.run(['bash', setup_env['TEST_SCRIPT_PATH']], env=setup_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert result.returncode == 0

    with open(os.path.join(setup_env['TEST_TEMP_DIR'], 'rear-tui.conf'), 'r') as f:
        config = f.read()
    assert "USE_STATIC_NETWORKING=YES" in config
    assert "AUTOEXCLUDE_MULTIPATH=y" in config

def test_config_bootloader(setup_env):
    write_responses(setup_env, [
        (0, "4"), # Edit Configuration
        (0, "4"), # Configure Bootloader
        (0, "UEFI"), # UEFI bootloader
        (0, ""), # Msgbox config saved
        (0, "8"), # Save and Return
        (0, ""), # Msgbox config saved
        (0, "6") # Exit
    ])
    result = subprocess.run(['bash', setup_env['TEST_SCRIPT_PATH']], env=setup_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert result.returncode == 0

    with open(os.path.join(setup_env['TEST_TEMP_DIR'], 'rear-tui.conf'), 'r') as f:
        config = f.read()
    assert "UEFI_BOOTLOADER=/boot/efi/EFI/redhat/grubx64.efi" in config
    assert "SECURE_BOOT_BOOTLOADER=/boot/efi/EFI/redhat/shimx64.efi" in config

def test_view_configuration(setup_env):
    write_responses(setup_env, [
        (0, "5"), # View Configuration
        (0, ""), # Textbox shown
        (0, "6") # Exit
    ])
    result = subprocess.run(['bash', setup_env['TEST_SCRIPT_PATH']], env=setup_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert result.returncode == 0

    with open(os.path.join(setup_env['TEST_TEMP_DIR'], 'whiptail_calls.log'), 'r') as f:
        calls = f.read()
    assert "--textbox" in calls
