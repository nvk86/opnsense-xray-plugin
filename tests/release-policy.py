"""Offline regression checks. Run with Python 3 and PHP 8 CLI."""
import json
import re
import subprocess
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
src = (root / 'install.sh').read_text()
xray = 'XTLS/Xray-core'
hev = 'heiher/hev-socks5-tunnel'
archive = 'Xray-freebsd-64.zip'
binary = 'hev-socks5-tunnel-freebsd-x86_64'
for repo in (xray, hev):
    assert f'https://api.github.com/repos/{repo}/releases/latest"' in src

# Exercise the installer functions, replacing only the absolute PHP path.
funcs = src[src.index('release_metadata_line()'):src.index('metadata_value()')]
funcs = funcs.replace('/usr/local/bin/php', 'php')
guard = src[src.index('if [ "$CURRENT_VERSION" != "not installed"'):src.index('STATE_DIR=$(mktemp -d /tmp/xray-state.')]
for version, ok in [('not installed', True), ('1.2.0', True), ('1.2.1', True),
                    ('1.2.2', True), ('1.1.9', False), ('1.2.3', False)]:
    result = subprocess.run(['sh', '-ec', 'die() { exit 1; }\n' + guard],
                            env={'CURRENT_VERSION': version, 'PLUGIN_VERSION': '1.2.2'})
    assert (result.returncode == 0) == ok, version


def release(repo, tag, names):
    return dict(tag_name=tag, draft=False, prerelease=False, assets=[
        dict(name=name, state='uploaded', digest='sha256:' + 'a'*64,
             browser_download_url=f'https://github.com/{repo}/releases/download/{tag}/{name}')
        for name in names])


def check(data, repo, ok):
    with tempfile.TemporaryDirectory(dir='.') as tmp:
        path = Path(tmp) / 'release.json'
        path.write_text(json.dumps(data))
        args = [archive, archive + '.dgst'] if repo == xray else [binary, '']
        result = subprocess.run(['sh', '-ec', funcs + '\nrelease_metadata_line "$@"',
                                 'test', str(path), *args, repo], capture_output=True, text=True)
        if ok:
            assert result.returncode == 0, result.stderr
            fields = result.stdout.strip().split('|')
            assert len(fields) == 6 and fields[-1] == 'stable'
            assert fields[0] == data['tag_name'].lstrip('v')
            assert fields[1] == 'a'*64 and fields[2].endswith('/' + args[0])
            assert bool(fields[3]) == bool(fields[4]) == (repo == xray)
        else:
            assert result.returncode in range(2, 8) and not result.stdout, result


for repo, tag, assets in [(xray, 'v26.11.9', [archive, archive+'.dgst']),
                          (hev, '2.21.0', [binary])]:
    good = release(repo, tag, assets)
    check(good, repo, True)
    for bad in ([good], {'message': 'rate limit'}, dict(good, draft=True),
                dict(good, prerelease=True), release(repo, 'snapshot', assets),
                release(repo, tag, assets[:-1]), release(repo, tag, assets*2)):
        check(bad, repo, False)
    for change in (dict(state='open'), dict(digest=None), dict(browser_download_url='https://invalid/')):
        bad = release(repo, tag, assets)
        bad['assets'][-1].update(change)
        check(bad, repo, False)

runtime = (root / 'plugin/scripts/Xray/xray-service-control.php').read_text()
draft = (root / 'plugin/mvc/app/controllers/OPNsense/Xray/Api/InstanceController.php').read_text()
for generator in (runtime, draft):
    assert "'password' => $publicKey" in generator and "'publicKey' =>" not in generator
    assert "'method' => $transport" in generator and "['reality_public_key']" in generator

# Build real runtime JSON without loading OPNsense or touching /conf.
code = ''.join(re.search(r'^function '+name+r'\(.*?^}', runtime, re.M | re.S)[0] + '\n'
               for name in ('xray_valid_iface', 'xray_valid_cidr', 'xray_valid_hev_cidr', 'xray_build_config'))
code += """
foreach (["raw", "grpc", "xhttp"] as $method) {
    $conf = xray_build_config([
        "tun_iface"=>"tun0", "tun_address"=>"169.254.100.1/32", "mtu"=>1500,
        "socks5_listen"=>"127.0.0.1", "socks5_port"=>10808, "transport"=>$method,
        "security"=>"reality", "server"=>"198.51.100.1", "port"=>443,
        "uuid"=>"00000000-0000-4000-8000-000000000001", "reality_sni"=>"example.org",
        "reality_public_key"=>str_repeat("A",43), "reality_short_id"=>"ab"
    ]);
    $stream = $conf["outbounds"][0]["streamSettings"];
    $r = $stream["realitySettings"];
    if ($stream["method"] !== $method || $r["password"] !== str_repeat("A",43) ||
        isset($r["publicKey"]) || $r["shortId"] !== "ab") exit(1);
}
"""
subprocess.run(['php', '-r', code], check=True)

# Use the actual reuse and cleanup functions with a stub checksum and
# temporary state. No service is contacted or restarted by these checks.
reuse = src[src.index('metadata_value()'):src.index('require_root_opnsense()')]
cleanup = src[src.index('installer_cleanup()'):src.index('extract_dgst_sha256()')]
with tempfile.TemporaryDirectory() as tmp:
    subprocess.run(['sh', '-ec', reuse + """
XRAY_BIN=missing HEV_BIN=/bin/sh HEV_UPSTREAM_INFO=metadata
HEV_VERSION=2.21.0 HEV_SHA256=abc
sha256() { echo abc; }
for record in snapshot:prerelease 2.21.0:prerelease 2.21.0:stable; do
    printf 'version=%s\\nchannel=%s\\n' "${record%:*}" "${record#*:}" > metadata
    assess_installed_upstream
    case "$record" in
      2.21.0:stable) test "$NEED_HEV" = 0 ;;
      *) test "$NEED_HEV" = 1 ;;
    esac
done
"""], cwd=tmp, check=True)
    for state, expected in [('0 0 0', ''), ('0 0 1', 'restart'), ('0 1 1', 'rollback'),
                            ('1 1 1', ''), ('0 1 1 failed', 'rollback')]:
        result = subprocess.run(['sh', '-c', cleanup + """
INSTALL_COMMITTED=$1 INSTALL_MUTATION_STARTED=$2 RUNTIME_STOP_ATTEMPTED=$3
STATE_DIR=state ROLLBACK_DIR=backup ROLLBACK_FAILED=0 SERVICE_CONTROL=stub
mkdir state backup || exit 3
warn() { :; }
restart_captured_instances_with() { echo restart; }
rollback_install() { echo rollback; test "$failure" != failed; }
failure=$4
trap installer_cleanup EXIT
exit 9
""", 'test', *state.split()], cwd=tmp, capture_output=True, text=True)
        assert result.returncode == 9 and result.stdout.strip() == expected, result
        assert (Path(tmp)/'backup').exists() == state.endswith('failed')
        assert not (Path(tmp)/'state').exists()

print('Release policy, upgrades, REALITY, HEV reuse and rollback dispatch passed')
