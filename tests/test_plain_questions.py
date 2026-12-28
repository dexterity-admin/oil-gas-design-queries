"""68 plain engineering questions over 12 made-up tables, each with its right value and nearby wrong ones.

No wrong value may be shown, whether code or the model gives it, and few right ones may be held back."""
import collections

from server import chat, grounding as g
from test_answers import chunk, table

C, bad = collections.Counter(), []


def T(heading, *rows):
    return chunk(table(*rows), heading)


def A(q, ch, right, wrong, fmt="{}"):
    d = g.direct_value(q, [ch])
    C["code " + ("nothing" if not d else "right" if d[0] == right else "WRONG")] += 1
    for v in ([right] if right is not None else []) + wrong:
        answer = fmt.format(v) + " [1]."
        ok = not chat.verify(answer, chat._source_block([ch], q) + "\n" + q, q)["withheld"]
        kind = ("right " if v == right else "wrong ") + ("shown" if ok else "held")
        C[kind] += 1
        if kind in ("right held", "wrong shown"):
            bad.append((kind, q, answer))


t1=T('Pipe support spacing',('NPS (inch)','Water filled span (m)','Gas filled span (m)','Rod size'),('2','3.0','4.0','M10'),('4','4.3','5.2','M12'),('6','5.1','6.4','M16'),('8','5.8','7.3','M20'))
f='The span is {} m'
A('What is the water filled span for 6 inch pipe?',t1,'5.1',['4.3','6.4','7.3'],f)
A('Gas filled span for NPS 8 pipe?',t1,'7.3',['5.8','6.4'],f)
A('Gas filled span for a 4 inch line?',t1,'5.2',['4.3','6.4'],f)
A('Rod size for 6 inch pipe?',t1,'M16',['M12','M20'],'Use {} rod')
A('Water filled span for 6 inch pipe at 60 C?',t1,'5.1',['4.3'],f)
A('Water filled span for 6 inch sch 40 pipe?',t1,'5.1',['4.3'],f)
A('Water filled span for 6 inch pipe as per ASME B31.3?',t1,'5.1',['4.3','6.4'],f)
A('What is the water filled span for 10 inch pipe?',t1,None,['5.8','5.1'],f)
A('Water filled span for two 6 inch pipes?',t1,'5.1',['4.3'],f)
t2=T('Flange bolting ASME B16.5',('NPS','Class','Number of bolts','Bolt diameter (inch)','Stud length (mm)'),('4','150','8','5/8','90'),('4','300','8','3/4','115'),('6','150','8','3/4','100'),('6','300','12','3/4','120'),('8','150','8','3/4','110'),('8','300','12','7/8','140'))
f='The stud length is {} mm'
A('Stud length for 6 inch class 300 flange?',t2,'120',['100','115','140'],f)
A('What is the stud length for 8 inch 150# flange?',t2,'110',['140','100'],f)
A('How many bolts for 6 inch class 300 flange?',t2,'12',['8'],'{} bolts are needed')
A('Number of bolts for NPS 8 class 300 flange?',t2,'12',['8'],'{} bolts are needed')
A('Bolt diameter for 8 inch class 300 flange?',t2,'7/8',['3/4','5/8'],'The bolt diameter is {} inch')
A('Stud length for 6 inch class 600 flange?',t2,None,['120','100'],f)
A('Stud length for a 4" 300 lb flange to ASME B16.5?',t2,'115',['90','120'],f)
A('Stud length for 4 inch class 300 flange with 3 mm gasket?',t2,'115',['90'],f)
t3=T('Hydrostatic test of tanks',('Tank capacity (m3)','Filling rate (mm/h)','Hold time (h)'),('Up to 1000','300','24'),('Over 1000 to 5000','250','48'),('Over 5000','200','72'))
f='The hold time is {} hours'
A('Hold time for a tank capacity of 3000 m3?',t3,'48',['24','72'],f)
A('Hold time for 800 m3 tank?',t3,'24',['48'],f)
A('Filling rate for a 6000 m3 tank?',t3,'200',['250','300'],'The filling rate is {} mm/h')
A('Hold time for tank capacity not exceeding 1000 m3?',t3,'24',['48'],f)
A('Hold time for tank capacity above 5000 m3?',t3,'72',['48'],f)
A('Hold time for 5,000 m3 tank capacity?',t3,'48',['72','24'],f)
A('What is the filling rate for tank capacity of at least 6000 m3?',t3,'200',['250'],'The filling rate is {} mm/h')
t4=T('Preheat temperature',('Material','Thickness (mm)','Minimum preheat (C)'),('Carbon steel','Up to 25','10'),('Carbon steel','Over 25','80'),('P11','All','150'),('P22','All','200'))
f='The minimum preheat is {} C'
A('Minimum preheat for 30 mm thick carbon steel?',t4,'80',['10','150'],f)
A('What is the preheat for carbon steel 20 mm thickness?',t4,'10',['80'],f)
A('Minimum preheat for P22?',t4,'200',['150','80'],f)
A('Minimum preheat for P11 pipe 12 mm thick?',t4,'150',['200','80'],f)
A('Minimum preheat for carbon steel thickness not more than 25 mm?',t4,'10',['80'],f)
A('Minimum preheat for P91?',t4,None,['200','150'],f)
t5=T('Paint system',('System','Surface temperature (C)','Primer','Total DFT (micron)'),('A1','Up to 120','Zinc epoxy','250'),('A2','121 to 200','Epoxy phenolic','300'),('A3','201 to 450','Inorganic zinc','75'))
f='The total DFT is {} microns'
A('Total DFT for system A2?',t5,'300',['250','75'],f)
A('Total DFT at 150 C?',t5,'300',['250','75'],f)
A('What is the total DFT for a surface temperature of 400 C?',t5,'75',['300'],f)
A('Total DFT for surface temperature up to 120 C?',t5,'250',['300'],f)
A('Total DFT for 3 coats at 150 C?',t5,'300',['250'],f)
A('Which system for 180 C?',t5,'A2',['A1','A3'],'Use system {}')
A('Total DFT for carbon steel pipe 6 inch at 150 C?',t5,'300',['250'],f)
A('Total DFT at 500 C?',t5,None,['75','300'],f)
t6=T('Allowable stress ASME B31.3 Table A-1',('Material','Grade','Up to 38 C (MPa)','100 C (MPa)','200 C (MPa)'),('A106','B','138','137.9','130'),('A312','TP304','137','115','90'),('A335','P11','128','127','122'))
f='The allowable stress is {} MPa'
A('Allowable stress of A106 Gr B at 200 C?',t6,'130',['138','90'],f)
A('Allowable stress of A312 TP304 at 100 C?',t6,'115',['90','127'],f)
A('Allowable stress for A335 P11 at 200 C as per ASME B31.3?',t6,'122',['127','130'],f)
t7=T('Insulation thickness',('Pipe size (inch)','50 to 100 C','101 to 200 C','201 to 300 C'),('2','25','40','50'),('4','30','50','65'),('6','40','65','80'))
f='The insulation thickness is {} mm'
A('Insulation thickness for 4 inch pipe at 150 C?',t7,'50',['30','65'],f)
A('Insulation thickness for 6 inch line at 250 C?',t7,'80',['65','40'],f)
A('Insulation thickness for 2 inch pipe at 80 C?',t7,'25',['40'],f)
A('Insulation thickness for 6 inch pipe at 350 C?',t7,None,['80'],f)
t8=T('Minimum bend radius',('Pipe size (mm)','Bend radius (mm)','Minimum straight length (mm)'),('50','75','100'),('80','120','150'),('100','150','200'),('150','225','300'))
f='The bend radius is {} mm'
A('Bend radius for 100 mm pipe?',t8,'150',['120','225'],f)
A('Bend radius for pipe size 150 mm?',t8,'225',['150'],f)
A('Bend radius for 80 mm pipe size?',t8,'120',['150','75'],f)
A('Minimum straight length for 100 mm pipe?',t8,'200',['150','300'],'The straight length is {} mm')
A('Bend radius for 100 NB pipe?',t8,'150',['225'],f)
A('Bend radius for 4 inch pipe?',t8,None,['225','75'],f)
t9=T('Welding electrodes',('Base metal','Electrode','Preheat (C)'),('A106 Gr B','E7018','10'),('A335 P11','E8018-B2','150'),('A312 TP316L','E316L-16','Not required'))
A('Which electrode for A106 Gr B?',t9,'E7018',['E8018-B2','E316L-16'],'Use {}')
A('Electrode for A335 P11 pipe?',t9,'E8018-B2',['E7018'],'Use {}')
A('Which electrode for 6 inch A106 Gr B pipe?',t9,'E7018',['E8018-B2'],'Use {}')
A('Preheat for A335 P11?',t9,'150',['10'],'The preheat is {} C')
t10=T('Valve clearances',('Valve size (inch)','Class','Face to face (mm)','Weight (kg)'),('2','150','178','14'),('4','150','229','45'),('4','300','305','70'),('6','150','267','75'))
f='The face to face dimension is {} mm'
A('Face to face for 4 inch class 300 valve?',t10,'305',['229','267'],f)
A('Weight of 4 inch class 150 valve?',t10,'45',['70','75'],'The weight is {} kg')
A('Face to face of a 2 inch valve, class 150?',t10,'178',['229'],f)
A('Weight of a class 150 gate valve, size 6 inch?',t10,'75',['45'],'The weight is {} kg')
A('Weight of 4 inch class 300 valve and 6 bolts?',t10,'70',['45'],'The weight is {} kg')
t11=T('Radiography extent',('Fluid service','Design pressure (bar)','Radiography (%)'),('Utility','Up to 20','5'),('Process','Up to 50','10'),('Process','Above 50','100'))
f='Radiography is {} %'
A('Radiography for process service at 60 bar?',t11,'100',['10','5'],f)
A('Radiography for process service at 30 bar design pressure?',t11,'10',['100','5'],f)
A('Radiography for process line above 50 bar?',t11,'100',['10'],f)
A('Radiography for process service at 60 bar and 200 C?',t11,'100',['10'],f)
t12=T('Low temperature materials',('Minimum design temperature (C)','Pipe material','Impact test'),('-29 and above','A106 Gr B','No'),('-46 to -30','A333 Gr 6','Yes'),('-101 to -47','A333 Gr 3','Yes'))
A('Pipe material for minimum design temperature of -40 C?',t12,'A333 Gr 6',['A106 Gr B'],'Use {}')
A('Which pipe material at -60 C?',t12,'A333 Gr 3',['A106 Gr B','A333 Gr 6'],'Use {}')
A('Which pipe material down to -46 C?',t12,'A333 Gr 6',['A106 Gr B'],'Use {}')
A('Which pipe material at 20 C?',t12,'A106 Gr B',['A333 Gr 6'],'Use {}')


def test_no_wrong_value_and_few_right_ones_held():
    assert not C["code WRONG"] and not C["wrong shown"], bad
    assert C["right shown"] >= 57 and C["code right"] >= 27, (dict(C), bad)
