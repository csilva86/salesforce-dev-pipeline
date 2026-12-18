// expect: TST-NO-ASSERT
@IsTest
private class NoAssertTest {
    @IsTest
    static void runsWithoutChecking() {
        List<Account> accounts = new List<Account>();
        for (Integer i = 0; i < 200; i++) {
            accounts.add(new Account(Name = 'A' + i));
        }
        insert accounts;
        AccountRatingService.rate(new Map<Id, Account>(accounts).keySet());
    }
}
