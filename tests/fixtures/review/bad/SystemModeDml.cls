// expect: APX-USER-MODE
/** Planted defect. */
public with sharing class SystemModeDml {
    /** @param records records */
    public static void save(List<Account> records) {
        update records;
    }
}
