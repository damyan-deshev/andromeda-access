import unittest

from andromeda_access.protocol import ProtocolError,card_plan,crc8,digits,frame,response


class ProtocolTests(unittest.TestCase):
    def test_crc_and_documented_card_vector(self):
        self.assertEqual(crc8(b'123456789'),0xA1)
        plan=card_plan(1,'0012320969','1234',bytes([11,7,0,0]),1,1)
        self.assertEqual(plan['data'],'00000102030200090609010203040b0700000101')
        self.assertEqual(frame(1,0xF0).hex(),'cb01f0010706ce')

    def test_digits_and_bad_frames_fail_closed(self):
        self.assertEqual(digits('0000042',10),bytes([0,0,0,0,0,0,0,0,4,2]))
        for value in ('-1','1.2','１２','12345678901'):
            with self.assertRaises(ValueError):digits(value,10)
        body=bytes([7,0xF2,0,0,0,1,3,0xE0])
        packet=b'\xcb'+body+digits(crc8(body),3)+b'\xce'
        self.assertEqual(response(packet,7,0xF2)['data'],bytes([0,0,0,1,3]))
        for bad in (packet[:-1],packet[:4]+b'\x08'+packet[5:]):
            with self.assertRaises(ProtocolError):response(bad,7,0xF2)
        with self.assertRaises(ProtocolError):response(packet,8,0xF2)

