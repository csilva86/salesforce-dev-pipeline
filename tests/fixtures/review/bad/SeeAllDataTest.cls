// expect: TST-SEEALLDATA
@IsTest(SeeAllData=true)
private class SeeAllDataTest {
    @IsTest
    static void usesOrgData() {
        Integer n = [SELECT COUNT() FROM Account LIMIT 200];
        Assert.isTrue(n >= 0, 'reads real data');
    }
}
