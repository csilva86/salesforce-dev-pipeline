// expect: APX-LOOP-SOQL
/** Planted defect. */
public with sharing class LoopSoqlService {
    /** @param accounts accounts */
    public static void run(List<Account> accounts) {
        for (Account a : accounts) {
            List<Contact> cs = [SELECT Id FROM Contact WHERE AccountId = :a.Id WITH USER_MODE];
            System.debug(cs.size());
        }
    }
}
