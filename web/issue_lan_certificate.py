"""Issue the local HTTPS certificate used by both TTgames LAN hosts on macOS."""
import fcntl
import os
import shutil
import ssl
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from .run_web import certificate_info, check_tls_paths, load_lan_tls


def certificate_is_current(cert, key, addresses):
    if not key.is_file():
        return False
    info = certificate_info(cert)
    expires = info.get('notAfter')
    required = {('IP Address', address) for address in ('127.0.0.1', *addresses)}
    return bool(expires and ssl.cert_time_to_seconds(expires) > time.time()
                and required.issubset(info.get('subjectAltName', ())))


def run_signing_command(command, **kwargs):
    try:
        # The PC launcher expects the first line of its LAN child's stdout to be JSON.
        subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                       encoding='utf-8', errors='replace', check=True, timeout=15, **kwargs)
    except subprocess.CalledProcessError as exc:
        raise ValueError(f'{Path(command[0]).name} 执行失败：{exc.stderr.strip() or exc}') from exc


def issue_certificate(tls_dir, addresses, *, only_if_needed=False):
    cert = tls_dir / 'cert.pem'
    key = tls_dir / 'key.pem'
    ca = tls_dir / 'rootCA.pem'
    ca_key = tls_dir / 'rootCA-key.pem'
    check_tls_paths(tls_dir, cert, key, ca_key)
    if only_if_needed and certificate_is_current(cert, key, addresses):
        return
    tls_dir.mkdir(parents=True, exist_ok=True)

    with (tls_dir / '.issue.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if only_if_needed and certificate_is_current(cert, key, addresses):
            return
        has_ca = ca.is_file()
        if has_ca != ca_key.is_file():
            missing = ca_key if has_ca else ca
            raise ValueError(f'缺少 {missing.name}，请恢复它以沿用原来的根证书。')
        tool_path = os.pathsep.join(filter(None, (os.environ.get('PATH'), '/opt/homebrew/bin', '/usr/local/bin')))
        mkcert = shutil.which('mkcert', path=tool_path)
        if not mkcert:
            raise ValueError('找不到 mkcert，请运行 brew install mkcert')

        with TemporaryDirectory(dir=tls_dir) as directory:
            pending = Path(directory)
            pending_cert = pending / cert.name
            request = pending / 'request.csr'
            # Keep the current key so replacing the certificate leaves a matching pair.
            signing_key = key
            if not key.exists():
                signing_key = pending / key.name
                run_signing_command(['/usr/bin/openssl', 'genrsa', '-out', signing_key, '2048'])
                signing_key.chmod(0o600)

            names = ['DNS:localhost', 'IP:127.0.0.1'] + [f'IP:{address}' for address in addresses]
            run_signing_command(['/usr/bin/openssl', 'req', '-new', '-key', signing_key, '-passin', 'pass:',
                                 '-out', request, '-subj', '/CN=localhost', '-addext',
                                 'subjectAltName=' + ','.join(names)])
            ca_dir = tls_dir if has_ca else pending
            run_signing_command([mkcert, '-cert-file', pending_cert, '-csr', request],
                                env={**os.environ, 'CAROOT': os.fspath(ca_dir)})

            load_lan_tls(pending_cert, signing_key, ca_dir / ca.name)
            if not certificate_is_current(pending_cert, signing_key, addresses):
                raise ValueError('新证书没有覆盖当前局域网 IP。')
            if not has_ca:
                (pending / ca_key.name).replace(ca_key)
                (pending / ca.name).replace(ca)
            if signing_key != key:
                signing_key.replace(key)
            pending_cert.replace(cert)


def main():
    from .run_web import TLS_DIR, lan_addresses

    try:
        addresses = lan_addresses(TLS_DIR / 'cert.pem')
        if not addresses:
            raise ValueError('未检测到局域网 IPv4 地址。请连接 Wi-Fi 或手机热点后重试。')
        issue_certificate(TLS_DIR, addresses)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise SystemExit(f'签发失败：{exc}') from None

    print(f'签发完成，证书已覆盖 {", ".join(addresses)}，位置为 {TLS_DIR / "cert.pem"}。')
    print('请重开电脑版游戏，或重启正在运行的 Web 联机服务。')


if __name__ == '__main__':
    main()
