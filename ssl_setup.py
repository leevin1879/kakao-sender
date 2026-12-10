"""HTTPS 인증서 검증 설정 (모든 네트워크 호출보다 먼저 import 될 것).

PyInstaller onefile 로 빌드하면 Python 이 시스템 CA 저장소를 못 찾아
urllib 의 HTTPS 요청이 [SSL: CERTIFICATE_VERIFY_FAILED] 로 실패한다.
게다가 사내 백신/방화벽(V3 등)이 TLS 를 가로채면(자체 인증서 주입)
certifi 번들에도 그 인증서가 없어 여전히 실패한다.

해결:
  1) truststore → Windows 인증서 저장소(SChannel)를 그대로 사용.
     Windows 가 신뢰하는 모든 CA + 백신/방화벽이 설치한 인증서까지 포함되므로
     기업/백신 환경에서도 검증이 통과한다.
  2) truststore 가 없거나 실패하면 certifi 번들을 기본 CA 로 사용.
  3) 그것도 안 되면 마지막 안전장치로 SSL_CERT_FILE 환경변수를 certifi 로 설정.

import 하는 것만으로 적용된다. urllib/requests 등 표준 ssl 을 쓰는 모든 코드에 반영.
"""
import os
import ssl


def _apply():
    # 1) truststore: OS 신뢰 저장소 사용 (가장 견고)
    try:
        import truststore

        truststore.inject_into_ssl()
        return "truststore"
    except Exception:
        pass

    # 2) certifi 번들을 기본 HTTPS 컨텍스트로
    try:
        import certifi

        cafile = certifi.where()
        os.environ.setdefault("SSL_CERT_FILE", cafile)
        os.environ.setdefault("REQUESTS_CA_BUNDLE", cafile)

        def _certifi_context(*_a, **_k):
            return ssl.create_default_context(cafile=cafile)

        ssl._create_default_https_context = _certifi_context
        return "certifi"
    except Exception:
        return "none"


APPLIED = _apply()
