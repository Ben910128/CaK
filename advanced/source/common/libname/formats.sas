proc format library=work;
 value attrisk
  .='Unknown'
  low-<2='Low'
  2-<4='Medium'
  4-high='High';
 value ageband
  .='Not supplied'
  low-<18='Minor'
  18-<35='Young'
  35-<60='Core'
  60-high='Senior';
 value $delivery
  'S'='SMS'
  'E'='Email'
  'N'='Suppressed'
  other='Unknown';
 value $consent
  'Y'='Opted in'
  'N'='Opted out'
  other='Unconfirmed';
 value $tier
  'A'='Premium'
  'B'='Standard'
  'C'='Basic'
  other='Review';
 value amountband
  .='Missing'
  low-<0='Overdraft'
  0='Zero'
  0<-<10000='Small'
  10000-<50000='Standard'
  50000-<200000='Plus'
  200000-high='Premier';
run;
proc format library=work;
 value horizon
  .='Not available'
  low-<0='Past'
  0='Today'
  1-7='This week'
  8-14='Next week'
  15-30='Within month'
  31-60='Within two months'
  61-high='Later';
 value urgency
  1='Contact now'
  2='Prioritized'
  3='Routine'
  other='Unassigned';
 value control
  0='Treatment'
  1='Control'
  other='Invalid';
 value $source
  'TERM'='Term deposits'
  'SAVER'='Savings'
  'FUND'='Funds'
  'BOND'='Callable bonds'
  other='Other';
 invalue consent_num
  'YES','Y','1'=1
  'NO','N','0'=0
  other=.;
run;
