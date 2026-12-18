// expect: APX-SOQL-INJECTION
/** Planted defect. */
public with sharing class InjectableQuery {
    /** @param name typed by a user @return accounts */
    public static List<Account> byName(String name) {
        return Database.query('SELECT Id FROM Account WHERE Name = \'' + name + '\'', AccessLevel.USER_MODE);
    }
}
