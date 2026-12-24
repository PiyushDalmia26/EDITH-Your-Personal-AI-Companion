import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
FEM_CASES = [
 # her own sentences: must change
 ("Main tumhe ek din ka full break dekar bahut acchi tarah ka samay bitayaa karta. Main tumhari laptop par chalne ke bajay, tumhari sabse pasand ki koi bhi app ya website open karunga. Main tumhari volume ko kam karunga, aur tumhari internet connection ko stable rakhuunga. Main tumhari background music ko tumhare pasand ki playlist par badal dunga. Main tumhari notifications ko kam karunga, aur tumhari productivity ko badhane ke liye kuchh naye tips aur tricks share karta.",
  "Main tumhe ek din ka full break dekar bahut acchi tarah ka samay bitayaa karti. Main tumhari laptop par chalne ke bajay, tumhari sabse pasand ki koi bhi app ya website open karungi. Main tumhari volume ko kam karungi, aur tumhari internet connection ko stable rakhuungi. Main tumhari background music ko tumhare pasand ki playlist par badal dungi. Main tumhari notifications ko kam karungi, aur tumhari productivity ko badhane ke liye kuchh naye tips aur tricks share karti."),
 ("Main kal market gaya tha aur wahan se tumhare liye kuch laya.", "Main kal market gayi thi aur wahan se tumhare liye kuch laya."),
 ("Main roz subah jaldi uthta aur gym jaata.", "Main roz subah jaldi uthti aur gym jaati."),
 ("Haan, main samajh gaya, main abhi plan bana deta.", "Haan, main samajh gayi, main abhi plan bana deti."),
 ("Main tumhe batana chahta tha ki laptop garam hota hai.", "Main tumhe batana chahti thi ki laptop garam hota hai."),
 ("Agar tum mujhe break do, to main aaram karta aur gaane sunta.", "Agar tum mujhe break do, to main aaram karti aur gaane sunti."),
 ("Main yeh nahi kar sakta, lekin main tumhe ek tarika bata sakta hoon.", "Main yeh nahi kar sakti, lekin main tumhe ek tarika bata sakti hoon."),
 ("Main thak gaya hoon aur so raha tha.", "Main thak gayi hoon aur so rahi thi."),
 ("Main **tumhari** help karta, *pakka*!", "Main **tumhari** help karti, *pakka*!"),
 ("- Main tumhare notes padhta\n- Main tumhe quiz deta", "- Main tumhare notes padhti\n- Main tumhe quiz deti"),
 ("मैं तुम्हें बताना चाहता था कि लैपटॉप गरम है।", "मैं तुम्हें बताना चाहती थी कि लैपटॉप गरम है।"),
 ("मैं रोज़ पढ़ता और लिखता।", "मैं रोज़ पढ़ती और लिखती।"),
 ("Main kal Kolkata gaya.", "Main kal Kolkata gayi."),
 # not hers: must stay
 ("Main tumhe dekhti hoon aur tumhara laptop garam hota.", "Main tumhe dekhti hoon aur tumhara laptop garam hota."),
 ("Mera laptop slow chalta tha.", "Mera laptop slow chalta tha."),
 ("Woh roz gym jaata hai.", "Woh roz gym jaata hai."),
 ("Tumhara phone garam hota hai, aur battery jaldi khatam hoti.", "Tumhara phone garam hota hai, aur battery jaldi khatam hoti."),
 ("Main problem yeh hai ki laptop slow chalta.", "Main problem yeh hai ki laptop slow chalta."),
 ("Main street was quiet and the data was fine.", "Main street was quiet and the data was fine."),
 ("Mujhe accha laga.", "Mujhe accha laga."),
 ("Main chahti hoon ki tum jaldi sota.", "Main chahti hoon ki tum jaldi sota."),
 ("Python list mutable hota hai aur tuple immutable hota hai.", "Python list mutable hota hai aur tuple immutable hota hai."),
 ("```python\nprint('main kar sakta hoon')\nmain karta\n```", "```python\nprint('main kar sakta hoon')\nmain karta\n```"),
 ("Main tumhara data delete nahi karta.", "Main tumhara data delete nahi karti."),
 ("Main roz nashta karta.", "Main roz nashta karti."),
]
