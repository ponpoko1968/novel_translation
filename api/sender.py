import argparse
import base64
import os
import pickle
from pathlib import Path
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from apiclient import errors
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email.mime.image import MIMEImage
from email.mime.audio import MIMEAudio
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
import mimetypes
import logging

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)


SCOPES = ["https://www.googleapis.com/auth/gmail.modify", "https://www.googleapis.com/auth/gmail.send"]

def get_credential():
    home = str(Path.home())
    sender = '.sender'
    token_path = os.path.join(home, sender , 'token.pickle')
    if os.path.exists(token_path):
        with open(token_path, 'rb') as token:
            cred = pickle.load(token)
            if cred and not cred.expired:
                return cred
            if cred and cred.expired and cred.refresh_token:
                logging.info('try to refresh access token')
                cred.refresh(Request())
                logging.info(f'access token refreshed success:{not cred.expired} ')
                with open(token_path, 'wb') as token:
                    pickle.dump(cred, token)
                return cred
    client_secret = os.path.join(home, sender, "client_secret.json")
    flow = InstalledAppFlow.from_client_secrets_file(client_secret, SCOPES)
    flow.run_local_server()
    cred = flow.credentials
    with open(token_path, 'wb') as token:
        pickle.dump(cred, token)
    return cred




def attach_file(file_path, message):
    content_type, encoding = mimetypes.guess_type(file_path)
    print('content_type={}, encoding={}'.format(content_type,encoding))
    if content_type is None or encoding is not None:
        content_type = "application/octet-stream"
    main_type, sub_type = content_type.split("/", 1)
    print('main_type='+main_type)
    if main_type == "text":
        with open(file_path, "rb") as fp:
            msg = MIMEText(fp.read(), _subtype=sub_type)
    elif main_type == "image":
        with open(file_path, "rb") as fp:
            msg = MIMEImage(fp.read(), _subtype=sub_type)
    elif main_type == "audio":
        with open(file_path, "rb") as fp:
            msg = MIMEAudio(fp.read(), _subtype=sub_type)
    elif main_type == "application":
        with open(file_path, "rb") as fp:
            msg = MIMEApplication(fp.read(), _subtype=sub_type)
    else:
        with open(file_path, "rb") as fp:
            msg = MIMEBase(main_type, sub_type)
            msg.set_payload(fp.read())
    p = Path(file_path)
    msg.add_header("Content-Disposition", "attachment", filename=p.name)
    message.attach(msg)
    return message


def make_draft(to: str, file_path: str):
    service = build('gmail', 'v1', credentials=get_credential())
    message = MIMEMultipart()
    message["to"] = to
    message["from"] = "ponpoko1968@gmail.com"
    message["subject"] = "ePub attached"


    enc = 'utf-8'
    msg = MIMEText ( "test text".encode(enc), _charset=enc)
    message.attach(msg)


    # msg = MIMEText ( body.encode(enc), _charset=enc)
    # message.attach(msg)
    with open(file_path, "rb") as fp:
        msg = MIMEApplication(fp.read(), _subtype="epub+zip")
        path = Path(file_path)
        msg.add_header("Content-Disposition", "attachment", filename=str(path.name))
        message.attach(msg)

    encode_message = base64.urlsafe_b64encode(message.as_bytes())
    _raw =  {"raw": encode_message.decode()}
    message = {'message': _raw}
    draft = service.users().drafts().create(userId='me', body=message).execute()

def send_email(to: str, file_path: str):
    """メールを直接送信する"""
    service = build('gmail', 'v1', credentials=get_credential())
    message = MIMEMultipart()
    message["to"] = to
    message["from"] = "ponpoko1968@gmail.com"
    message["subject"] = "ePub attached"

    enc = 'utf-8'
    msg = MIMEText("test text".encode(enc), _charset=enc)
    message.attach(msg)

    # ePubファイルを添付
    with open(file_path, "rb") as fp:
        msg = MIMEApplication(fp.read(), _subtype="epub+zip")
        path = Path(file_path)
        msg.add_header("Content-Disposition", "attachment", filename=str(path.name))
        message.attach(msg)

    try:
        # メッセージをエンコードして送信
        encode_message = base64.urlsafe_b64encode(message.as_bytes())
        raw_message = {"raw": encode_message.decode()}
        
        # 直接送信（下書きではなく）
        result = service.users().messages().send(userId='me', body=raw_message).execute()
        logger.info(f"メールが正常に送信されました。メッセージID: {result['id']}")
        print(f"メール送信完了: {result['id']}")
        return result
        
    except errors.HttpError as error:
        logger.error(f"メール送信エラー: {error}")
        print(f'An error occurred: {error}')
        return None

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('to',
                        help='宛先')
    parser.add_argument('file',
                        help='ファイルのパス')
    args = parser.parse_args()

    send_email(args.to, args.file)

if __name__ == '__main__':
    main()
