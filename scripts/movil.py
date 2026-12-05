#!/usr/bin/env python3
"""
Probar los mensajes de voz en el móvil, en el wifi de casa, sin publicar nada.

El navegador solo deja descifrar (crypto.subtle) en páginas con candado, y
`servidor.py --red` es http://192.168…, sin candado: ahí la página de un
mensaje dice que no puede abrirlo. Esto le pone candado al servidor local con
un certificado hecho en esta máquina, solo para probar.

    python scripts/servidor.py --movil

Arranca, además del de siempre, un servidor https en el puerto 8443 de la red
local. El panel enseña en cada mensaje un QR de prueba que apunta ahí.

Lo que hay que saber:

- El certificado no lo firma nadie de confianza, así que la primera vez el
  teléfono avisa de que «la conexión no es privada». Es el tuyo: se acepta y
  se sigue. No es un certificado para usar fuera de esta prueba.
- Se guarda en privado/certificado-movil/ (fuera de git) y se rehace solo si
  cambia la IP de la computadora o si caduca (dura 90 días).
- Mientras está encendido, cualquiera de tu wifi puede ver el sitio y pedir
  sobres, igual que con --red. Los sobres van cifrados y la llave solo está
  en el QR, así que sin él no oye nada. El panel sigue siendo solo de esta
  máquina.
"""

import datetime
import ipaddress
import socket
import ssl
import threading

from rutas import CERTIFICADO_MOVIL

PUERTO_MOVIL = 8443
DIAS = 90


def ip_local():
    """La IP de esta computadora en el wifi (192.168.x.x o parecida).

    Un socket UDP «conectado» a una dirección privada no manda nada: solo le
    pregunta al sistema por qué interfaz saldría, y esa es la del wifi.
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.254.254.254", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def _sirve(ruta_cert, ip):
    """¿El certificado guardado vale para esta IP y le quedan al menos 2 días?"""
    from cryptography import x509

    try:
        cert = x509.load_pem_x509_certificate(ruta_cert.read_bytes())
        nombres = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        ips = {str(d) for d in nombres.get_values_for_type(x509.IPAddress)}
        caduca = cert.not_valid_after_utc
    except Exception:
        return False
    return ip in ips and caduca - datetime.datetime.now(datetime.timezone.utc) > datetime.timedelta(days=2)


def certificado(ip):
    """(cert.pem, llave.pem) para esta IP: los guardados, o unos nuevos."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    CERTIFICADO_MOVIL.mkdir(parents=True, exist_ok=True)
    ruta_cert = CERTIFICADO_MOVIL / "cert.pem"
    ruta_llave = CERTIFICADO_MOVIL / "llave.pem"
    if ruta_llave.is_file() and _sirve(ruta_cert, ip):
        return ruta_cert, ruta_llave

    llave = ec.generate_private_key(ec.SECP256R1())
    nombre = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "DecoGarden, pruebas en el movil")])
    ahora = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(nombre)
        .issuer_name(nombre)
        .public_key(llave.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(ahora - datetime.timedelta(minutes=5))
        .not_valid_after(ahora + datetime.timedelta(days=DIAS))
        .add_extension(x509.SubjectAlternativeName([
            x509.DNSName("localhost"),
            x509.IPAddress(ipaddress.ip_address(ip)),
            x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
        ]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(llave, hashes.SHA256())
    )
    ruta_llave.write_bytes(llave.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ))
    ruta_cert.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return ruta_cert, ruta_llave


def arrancar(servidor_cls, manejador, ip, puerto=PUERTO_MOVIL):
    """Enciende el servidor https en la red local, en un hilo aparte.

    Devuelve la dirección base (https://<ip>:<puerto>) para armar los QR.
    """
    ruta_cert, ruta_llave = certificado(ip)
    contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    contexto.minimum_version = ssl.TLSVersion.TLSv1_2
    contexto.load_cert_chain(ruta_cert, ruta_llave)

    class ServidorSeguro(servidor_cls):
        """El de siempre, con el saludo TLS dentro del hilo de cada conexión.

        Si se hiciera al aceptar, un teléfono que se queda mirando el aviso
        del certificado sin cerrar la conexión dejaría a todos los demás
        esperando. Así, cada conexión se arregla sola y con plazo.
        """

        def finish_request(self, request, client_address):
            request.settimeout(20)
            try:
                tls = contexto.wrap_socket(request, server_side=True)
            except OSError:
                return  # cortó el saludo: la primera vez, por el aviso del certificado
            try:
                super().finish_request(tls, client_address)
            finally:
                tls.close()

    servidor = ServidorSeguro(("0.0.0.0", puerto), manejador)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    return f"https://{ip}:{puerto}"
