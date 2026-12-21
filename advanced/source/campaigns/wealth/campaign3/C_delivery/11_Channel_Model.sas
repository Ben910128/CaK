/* Independent DS2 scoring and optional SAS/STAT sensitivity analysis. */
proc ds2;
 data work.ds2_signal(overwrite=yes);
  dcl double adjusted;
  method run();
   set wrk.target;
   if risk_level>=4 then adjusted=metric*0.75;
   else adjusted=metric*0.95;
  end;
 enddata;
run;
quit;
proc sql;
 create table work.model_input as
 select cust_id,
        age,
        risk_level,
        accounts,
        adjusted,
        metric,
        case when segment='A' then 1 else 0 end as premium
 from work.ds2_signal
 where not missing(segment);
quit;
%macro score_model;
 %if %sysprod(STAT) %then %do;
  ods exclude all;
  ods output ParameterEstimates=work.coefficients;
  proc logistic data=work.model_input descending;
   class risk_level / param=ref;
   model premium=age accounts adjusted risk_level
       / selection=stepwise
         slentry=0.1
         slstay=0.1;
   output out=work.predictions
    p=prob
    reschi=pearson;
  run;
  ods output close;
  ods exclude none;
  proc glm data=work.model_input;
   class risk_level;
   model metric=age accounts risk_level;
   output out=work.residuals
    predicted=fit
    residual=res;
  quit;
 %end;
%mend;
%score_model;
ods rtf file="&outdir./&batch._fund.rtf";
proc report data=work.model_input nowd;
 column risk_level premium adjusted;
 define risk_level / group;
 define premium / group;
 define adjusted / analysis mean;
run;
proc sgplot data=work.model_input;
 vbox adjusted / category=risk_level;
run;
ods rtf close;
