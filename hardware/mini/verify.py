"""Check exported KiCad net contracts and saved reports. Run with Python 3."""
import csv, json, re
from pathlib import Path
import xml.etree.ElementTree as ET
root = Path(__file__).resolve().parent
nets = {}
for name in ['R2','M1','P40']:
    board = root / name
    report = board/'verification'
    drc = json.loads((report/'drc.json').read_text(encoding='utf-8'))
    for key in ('violations','unconnected_items','schematic_parity'):
        if drc[key]:
            raise ValueError((name, key, drc[key]))
    if not re.search(r'ERC messages: 0\s+Errors 0\s+Warnings 0', (report/'erc.txt').read_text(encoding='utf-8')):
        raise ValueError(name+' ERC')
    for n in ET.parse(board/'nets.xml').findall('.//nets/net'):
        for node in n.findall('node'):
            nets[name,node.get('ref'),node.get('pin')] = n.get('name').lstrip('/')
    print(name, 'saved ERC, DRC, parity and connectivity clean')

def check(board, ref, spec):
    for pin, expected in spec.items():
        key = board,ref,str(pin)
        if nets.get(key) != expected:
            raise ValueError((key, expected, nets.get(key)))

check('R2','U1',{4:'LEFT_A',5:'LEFT_B',7:'VBAT_ADC',8:'LEFT_SW',9:'A1',10:'ENC_BIAS',11:'BL_PWM',12:'P1',27:'STAT1',28:'STAT2',30:'SCK_RAW',31:'LCD_DC',33:'LCD_CS',36:'LCD_RST',37:'MOSI_RAW'})
check('R2','ENC1',{'A':'LEFT_A','B':'LEFT_B','S1':'LEFT_SW','S2':'GND','C':'GND'})
check('R2','SW1',{1:'A1',3:'GND'})
check('R2','SW6',{1:'P1',3:'GND'})
check('R2','J3',{1:'BAT',2:'NTC',3:'GND'})
check('R2','J2',{'A9':'VBUS','B9':'VBUS','A5':'CC1','B5':'CC2','A12':'GND','B12':'GND'})
check('M1','U1',{27:'A1_GPIO16',37:'PWM_P1',10:'INHIBIT_GPIO25'})
check('M1','J1',{1:'DATA_A1',2:'VIN_RAW'})
check('M1','U6',{1:'VCC_5V',2:'A1_GPIO16',18:'A1_5V_RAW',19:'GND',20:'VCC_5V'})
check('M1','J7',{1:'VCC_5V',2:'DRIVE_ENABLE',3:'PWM_P1',4:'GND'})
check('P40','J7',{1:'V5',2:'ENABLE',3:'PWM',4:'GND'})
check('P40','U10',{1:'ENABLE',2:'PWM',3:'GND',4:'GND',6:'V5',7:'DRIVE',8:'GND',9:'GND'})
check('P40','J1',{1:'DRAIN'})
check('P40','J2',{1:'GND'})
for i in range(1,5):
    gate = 'G'+str(i)
    check('P40',f'Q{i}',{1:'GND',2:'GND',3:'GND',4:gate,5:'DRAIN',6:'DRAIN',7:'DRAIN',8:'DRAIN'})
    check('P40',f'R{i}',{1:gate,2:'DRIVE'})
    check('P40',f'R{10+i}',{1:gate,2:'GND'})
print('Remote, controller, link and four power branches match the expected net assignments.')
