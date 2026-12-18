// expect: APX-LOOP-DML
/** Planted defect. */
public with sharing class LoopDmlService {
    /** @param accounts accounts */
    public static void run(List<Account> accounts) {
        for (Account a : accounts) Database.update(a, AccessLevel.USER_MODE);
    }
}
