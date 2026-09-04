*** Settings ***
Documentation     ตัวอย่างการใช้งาน keyword จาก RequestsLog.py
...               (Send Request GET, POST, PUT, PATCH, DELETE, HEAD, OPTIONS)
...               ใช้ https://httpbin.org และ https://jsonplaceholder.typicode.com
...               เป็น API สาธารณะสำหรับทดสอบ
Library           RequestsLog.py


*** Variables ***
${BASE_URL}       https://jsonplaceholder.typicode.com
${HTTPBIN_URL}    https://httpbin.org


*** Test Cases ***
GET Request 
    ${response}=    Send Request GET    ${BASE_URL}/posts/1
    Should Be Equal As Integers    ${response.status_code}    200
    Should Not Be Empty    ${response.json()}[title]

POST Request พร้อม JSON Body
    ${body}=    Create Dictionary    title=hello    body=world    userId=1
    ${response}=    Send Request POST    ${BASE_URL}/posts    json=${body}    expected_status=201
    Should Be Equal As Strings    ${response.json()}[title]    hello

PUT Request สำหรับแก้ไขข้อมูลทั้งก้อน
    ${body}=    Create Dictionary    id=1    title=updated title    body=updated body    userId=1
    ${response}=    Send Request PUT    ${BASE_URL}/posts/1    json=${body}    expected_status=200
    Should Be Equal As Strings    ${response.json()}[title]    updated title

PATCH Request สำหรับแก้ไขข้อมูลบางส่วน
    ${body}=    Create Dictionary    title=patched title
    ${response}=    Send Request PATCH    ${BASE_URL}/posts/1    json=${body}    expected_status=200
    Should Be Equal As Strings    ${response.json()}[title]    patched title

DELETE Request
    ${response}=    Send Request DELETE    ${BASE_URL}/posts/1    expected_status=200
    Log    ลบสำเร็จด้วยสถานะ ${response.status_code}


