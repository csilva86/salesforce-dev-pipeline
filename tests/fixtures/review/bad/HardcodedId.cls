// expect: APX-HARDCODED-ID
/** Planted defect. */
public with sharing class HardcodedId {
    /** @return the owner */
    public static Id defaultOwner() {
        return '005000000000001AAA';
    }
}
