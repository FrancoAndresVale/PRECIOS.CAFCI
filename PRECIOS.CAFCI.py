import requests
from email.mime.text import MIMEText
import base64
import os.path
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload
import io
import re

# === CONFIGURACIÓN OAUTH PARA GOOGLE DRIVE Y GMAIL ===
SCOPES = [
    'https://www.googleapis.com/auth/drive',
    'https://www.googleapis.com/auth/gmail.send'
]

def crear_servicio_oauth():
    """
    Crea servicios de Google Drive y Gmail usando OAuth.
    """
    creds = None
    script_dir = os.path.dirname(os.path.abspath(__file__))
    client_secret_file_path = os.path.join(script_dir, 'RUTA ABSOLUTA A CREDENCIALES.json')
    token_file_path = os.path.join(script_dir, 'TOKEN.json')
    
    if os.path.exists(token_file_path):
        creds = Credentials.from_authorized_user_file(token_file_path, SCOPES)
    
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            print("Refrescando token...")
            creds.refresh(Request())
        else:
            print("Generando nuevo token...")
            flow = InstalledAppFlow.from_client_secrets_file(client_secret_file_path, SCOPES)
            creds = flow.run_local_server(port=0)
        
        with open(token_file_path, 'w') as token:
            token.write(creds.to_json())
        print(f"Token guardado/actualizado en: {token_file_path}")
    
    drive_service = build('drive', 'v3', credentials=creds)
    gmail_service = build('gmail', 'v1', credentials=creds)
    
    return drive_service, gmail_service

def enviar_correo_gmail(gmail_service, remitente, destinatario, asunto, cuerpo):
    """
    Envía un correo electrónico utilizando la API de Gmail.
    """
    try:
        mensaje = MIMEText(cuerpo)
        mensaje['to'] = destinatario
        mensaje['from'] = remitente
        mensaje['subject'] = asunto
        
        mensaje_raw = base64.urlsafe_b64encode(mensaje.as_bytes()).decode()
        cuerpo_mensaje = {'raw': mensaje_raw}
        
        gmail_service.users().messages().send(userId='me', body=cuerpo_mensaje).execute()
        return True
    except Exception as e:
        print(f"❌ Error al enviar el correo: {e}")
        return False

def main():
    try:
        # Crear servicios OAuth
        print("🔐 Iniciando autenticación OAuth...")
        drive_service, gmail_service = crear_servicio_oauth()
        
        # === PASO 1: Descargar archivo desde API de CAFCI ===
        print("📥 Descargando archivo desde API Pública de CAFCI...")
        
        url = "https://api.pub.cafci.org.ar/pb_get" 

        # Headers para simular un navegador de forma más robusta
        headers = {
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.1 Safari/605.1.15',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
            'Accept-Encoding': 'gzip, deflate, br',
            'Accept-Language': 'es-ES,es;q=0.9,en;q=0.8',
            'Connection': 'keep-alive',
            'Referer': 'https://www.cafci.org.ar/',
            'Cache-Control': 'max-age=0',
            'Sec-Fetch-Dest': 'document',
            'Sec-Fetch-Mode': 'navigate',
            'Sec-Fetch-Site': 'none',
            'Sec-Fetch-User': '?1',
            'Upgrade-Insecure-Requests': '1',
        }
        
        response = None
        
        try:
            
            # Usar requests.Session para manejar posibles cookies de sesión
            with requests.Session() as s:
                s.headers.update(headers)
                print("🌐 Iniciando sesión virtual (intento de obtener cookies)...")
                # Simular una visita a la web principal antes de descargar el archivo
                s.get("https://www.cafci.org.ar/", timeout=10) 
                
                response = s.get(url, allow_redirects=True, timeout=30)
                
        except requests.exceptions.RequestException as e:
            
            # Fallo de red (Timeout, DNS, etc.)
            print(f"❌ Error de conexión al descargar de CAFCI: {e}")
            print("🛑 Deteniendo el proceso.")
            return

        # ⚠️ CORRECCIÓN CRÍTICA: DETENER PROCESO SI NO ES 200 (ej. 401 Unauthorized)
        if response.status_code != 200:
            print(f"❌ Error al descargar. Código: {response.status_code}.")
            error_content = response.text[:200] if response.text else "Sin respuesta textual."
            print(f"Respuesta del servidor: {error_content}")
            print("🛑 Deteniendo el proceso debido a fallo de descarga/autorización.")
            
            # Intento de notificar el error por correo antes de salir
            enviar_correo_gmail(
                gmail_service=gmail_service,
                remitente='MAIL',
                destinatario='MAIL A NOTIFICAR',
                asunto='ERROR EN CARGA CAFCI (NO 200)',
                cuerpo=f'Fallo al descargar de CAFCI. Código: {response.status_code}. Respuesta: {error_content}'
            )
            return 
        
        # --- Si llegamos aquí, la descarga fue exitosa (200 OK) ---
        print("✅ Descarga exitosa.")

        # Obtener nombre original del archivo
        content_disp = response.headers.get("Content-Disposition", "")
        match = re.search('filename="(.+)"', content_disp)
        filename = match.group(1) if match else "archivo_desconocido.xlsx"
        
        print(f"📄 Archivo descargado: {filename}")
        
        # Crear archivo en memoria (buffer)
        file_buffer = io.BytesIO(response.content) 
        
        # Verificar que la carpeta existe
        folder_id = 'ID CARPETA DRIVE'
        try:
            folder = drive_service.files().get(
                fileId=folder_id,
                fields='id, name'
            ).execute()
            print(f"📂 Subiendo a carpeta: {folder['name']} (ID: {folder['id']})")
        except Exception as e:
            print(f"❌ Error al acceder a la carpeta de almacenamiento: {e}")
            return
        
        # === PASO 2: Subir copia a carpeta de almacenamiento ===
        print("📤 Subiendo copia a carpeta de almacenamiento...")
        media = MediaIoBaseUpload(
            file_buffer, 
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 
            resumable=True
        )
        
        file_metadata = {
            'name': filename,
            'parents': [folder_id]
        }     
        storage_result = drive_service.files().create(
            body=file_metadata, 
            media_body=media, 
            fields='id'
        ).execute()
        
        print(f"✅ Copia guardada con ID: {storage_result['id']}")
        
        # === PASO 3: Reemplazar contenido del archivo ===
        print("🔄 Actualizando archivo...")
        file_buffer.seek(0)  # Reiniciar buffer para la segunda subida
        media = MediaIoBaseUpload(
            file_buffer, 
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 
            resumable=True
        )
        
        file_id_to_update = 'ID CARPETA'
        updated_metadata = {'name': 'NOMBRE ARCHIVO'}
        
        try:
            existing_file = drive_service.files().get(
                fileId=file_id_to_update,
                fields='id, name'
            ).execute()
            print(f"📄 Actualizando archivo: {existing_file['name']}")
        except Exception as e:
            print(f"❌ Error al acceder al archivo para actualizar: {e}")
            return
        
        drive_service.files().update(
            fileId=file_id_to_update,
            body=updated_metadata,
            media_body=media
        ).execute()
        
        print(f"✅ Archivo '{filename}' procesado exitosamente")
        
        # === PASO 4: Enviar correo de notificación ===
        print("📧 Enviando correo de notificación...")
        correo_enviado = enviar_correo_gmail(
            gmail_service=gmail_service,
            remitente='MAIL',
            destinatario='MAIL A NOTIFICAR',
            asunto='AVISO DE CARGA EXITOSA',
            cuerpo=f'Se ha realizado exitosamente la carga y actualización de la planilla: {filename}'
        )
        
        if correo_enviado:
            print("🎉 Proceso completado exitosamente")
        else:
            print("⚠️ Proceso completado pero hubo un error al enviar el correo")
            
    except Exception as e:
        print(f"❌ Error general en el proceso: {e}")
        # Intentar enviar correo de error (solo si gmail_service fue creado)
        try:
            if 'gmail_service' in locals() or 'gmail_service' in globals():
                 enviar_correo_gmail(
                    gmail_service=gmail_service,
                    remitente='MAIL',
                    destinatario='MAIL A NOTIFICAR',
                    asunto='ERROR FATAL EN PROCESO DE CARGA',
                    cuerpo=f'Error en el proceso de carga: {str(e)}'
                )
        except:
            pass

if __name__ == "__main__":
    main()
