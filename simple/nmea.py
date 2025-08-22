from pynmeagps import NMEAMessage
from pynmeagps.nmeareader import NMEAReader


def errhandler(err):
    """
    Handles errors output by iterator.
    """

    print(f"\nERROR: {err}\n")


def read(stream, errorhandler):
    """
    Reads and parses UBX message data from stream.
    """
    # pylint: disable=unused-variable


    msgcount = 0

    nmr = NMEAReader(
        stream,validate=0, nmeaonly=False, quitonerror=False, errorhandler=errorhandler
    )
    for raw, parsed_data in nmr:

        if parsed_data:
            #if parsed_data.msgID == 'RMC':
            # print(type(parsed_data.time),parsed_data.time,parsed_data.date)
            # print(parsed_data.serialize())
            print(vars(parsed_data))
        msgcount += 1

    print(f"\n{msgcount} messages read.\n")


if __name__ == "__main__":

    filename = r'H:\tmp\merge\20231205_F9P-六分生产-GNSS2-8005_105.NMEA'
    # filename = r'H:\sttsimple\浮点数真值100HZ_NMEA.txt'

    print(f"\nOpening file {filename}...\n")
    with open(filename, "rb") as fstream:
        read(fstream, errhandler)
    print("\nProcessing Complete")