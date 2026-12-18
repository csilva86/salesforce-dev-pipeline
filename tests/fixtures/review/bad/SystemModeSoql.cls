// expect: APX-USER-MODE
/** Planted defect. */
public with sharing class SystemModeSoql {
    /** @return accounts */
    public static List<Account> all() {
        return [SELECT Id, Name FROM Account LIMIT 10];
    }
}
