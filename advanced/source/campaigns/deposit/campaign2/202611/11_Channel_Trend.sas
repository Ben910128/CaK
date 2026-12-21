/* Monthly trend matrix and breakpoint detection. SAS/IML is optional. */
proc sort data=work.monthly out=work.timeseries;
 by cust_id mo;
run;
data work.changes;
 set work.timeseries;
 by cust_id;
 prev_mean=lag(mean_bal);
 last_diff=dif(mean_bal);
 retain running_max;
 if first.cust_id then do;
   call missing(prev_mean,last_diff);
   running_max=mean_bal;
 end;
 running_max=max(running_max,mean_bal);
 if prev_mean>0 then growth=last_diff/prev_mean;
 if running_max>0 then drawdown=mean_bal/running_max-1;
 if last.cust_id then output;
run;
proc sql;
 create table work.trend_features as
 select a.cust_id,
        a.mean_bal,
        a.drawdown,
        a.growth,
        b.metric
 from work.changes a
 inner join wrk.target b
 on a.cust_id=b.cust_id
 where nmiss(a.drawdown,a.growth)=0;
quit;
proc corr data=work.trend_features
 spearman pearson
 outp=work.pearson;
 var metric drawdown growth;
run;
%macro matrix_check;
 %if %sysprod(IML) %then %do;
  proc iml;
   use work.trend_features;
   read all var {metric drawdown growth} into x;
   close work.trend_features;
   if nrow(x)>3 then do;
    covariance=cov(x);
    call eigen(lambda,vectors,covariance);
    create work.eigenvalues from lambda;
    append from lambda;
    close work.eigenvalues;
   end;
  quit;
 %end;
%mend;
%matrix_check;
ods pdf file="&outdir./&batch._trend.pdf";
proc sgplot data=work.trend_features;
 scatter x=growth y=drawdown;
 refline 0 / axis=x;
run;
proc means data=work.trend_features n min max mean;
 var growth drawdown;
run;
ods pdf close;
