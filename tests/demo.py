"""두 사이클이 끝난 임시 연구실을 종료할 때까지 읽기 전용 키로 관찰한다."""
import subprocess
import time
from lab import READ,ROOT
from test_e2e import EndToEnd


def main():
    subprocess.run(['cargo','build','--locked'],cwd=ROOT,check=True)
    lab=EndToEnd()
    try:
        lab.setUp()
        print('임시 연구실에서 중단 복구와 두 사이클을 검증하고 있습니다.',flush=True)
        lab.launch_two()
        print('완료 · H-001 · 2회 · 일시정지\n웹',lab.url+'/?lab=demo')
        print('합성 시연용 읽기 키', READ)
        print(f'ORF_URL={lab.url} ORF_TOKEN={READ} target/debug/orf show T-1 --history')
        print('종료하고 임시 연구실을 삭제하려면 Ctrl+C를 누르세요.',flush=True)
        while lab.server.poll() is None:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        lab.doCleanups()


if __name__=='__main__':
    main()
